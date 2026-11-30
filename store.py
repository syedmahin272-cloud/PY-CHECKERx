"""Storage for the checker bot — NO database, NO DATABASE_URL.

Everything lives in one JSON file (`data.json`) in memory, saved
atomically (write temp file + replace) under one lock, so two
requests can never corrupt it or lose points. This fixes the
original file's bug (plain rewrite, no lock) that could wipe every
user's points.

Honest limit: Render gives each deploy a fresh filesystem, so
points/settings reset on REDEPLOY. Restarts keep the file. If
persistence across deploys is ever needed, a database can be
added back later — the bot's logic does not depend on this file.
"""
import asyncio
import json
import logging
import os
from datetime import date, timedelta

log = logging.getLogger(__name__)

DATA_FILE = os.environ.get("DATA_FILE", "data.json")


def _blank_user() -> dict:
    return {"points": 0, "streak": 0, "last_bonus": None,
            "format": "text", "view_mode": "all", "banned": False,
            "total_checks": 0}


class Store:
    def __init__(self, path: str = DATA_FILE):
        self.path = path
        self._lock = asyncio.Lock()
        self.data: dict = {"users": {}, "payments": [],
                           "next_payment_id": 1}
        self._load()

    def _load(self) -> None:
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict) and "users" in raw:
                self.data = raw
                self.data.setdefault("payments", [])
                self.data.setdefault("next_payment_id", 1)
                log.info("Loaded %s (%d users)",
                         self.path, len(self.data["users"]))
            else:
                raise ValueError("bad shape")
        except Exception:
            # Corrupt file must never wipe everyone: keep a backup
            # and start fresh instead of crashing.
            bak = self.path + ".corrupt"
            try:
                os.replace(self.path, bak)
            except OSError:
                pass
            log.exception("data file corrupt — backed up to %s, "
                          "starting fresh", bak)

    async def _save(self) -> None:
        tmp = self.path + ".tmp"
        payload = json.dumps(self.data, ensure_ascii=False, indent=2)
        loop = asyncio.get_running_loop()

        def _write():
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(payload)
            os.replace(tmp, self.path)

        await loop.run_in_executor(None, _write)

    # ---------------------------------------------------------------- users
    def user(self, user_id: int) -> dict:
        users = self.data["users"]
        key = str(user_id)
        if key not in users:
            users[key] = _blank_user()
        return users[key]

    def get_points(self, user_id: int) -> int:
        return int(self.user(user_id)["points"])

    async def change_points(self, user_id: int, delta: int) -> int | None:
        """Add delta (negative = deduct). Returns the new balance, or
        None when the deduction would go below zero (nothing moves)."""
        async with self._lock:
            u = self.user(user_id)
            new_balance = int(u["points"]) + delta
            if new_balance < 0:
                return None
            u["points"] = new_balance
            await self._save()
        return new_balance

    async def transfer_points(self, from_id: int, to_id: int,
                              amount: int) -> bool:
        if amount <= 0:
            return False
        async with self._lock:
            sender = self.user(from_id)
            if int(sender["points"]) < amount:
                return False
            self.user(to_id)  # create receiver if needed
            sender["points"] = int(sender["points"]) - amount
            self.data["users"][str(to_id)]["points"] = (
                int(self.data["users"][str(to_id)]["points"]) + amount)
            await self._save()
        return True

    # -------------------------------------------------------------- settings
    def get_settings(self, user_id: int) -> dict:
        u = self.user(user_id)
        return {"format": u.get("format", "text"),
                "view_mode": u.get("view_mode", "all")}

    async def set_settings(self, user_id: int, **kw) -> dict:
        async with self._lock:
            u = self.user(user_id)
            if kw.get("format") in ("text", "txt", "csv"):
                u["format"] = kw["format"]
            if kw.get("view_mode") in ("all", "fresh"):
                u["view_mode"] = kw["view_mode"]
            await self._save()
        return self.get_settings(user_id)

    # ------------------------------------------------------------ daily bonus
    async def claim_daily_bonus(self, user_id: int, today: date,
                                base: int = 5) -> tuple[bool, int, int]:
        """Atomic claim: two taps at once cannot pay twice. Streak
        adds +1/day, capped at +5 extra. Returns (claimed, amount, streak)."""
        async with self._lock:
            u = self.user(user_id)
            last = u.get("last_bonus")
            if last == today.isoformat():
                return False, 0, int(u["streak"])
            if last == (today - timedelta(days=1)).isoformat():
                streak = int(u["streak"]) + 1
            else:
                streak = 1
            amount = base + min(streak - 1, 5)
            u["points"] = int(u["points"]) + amount
            u["streak"] = streak
            u["last_bonus"] = today.isoformat()
            await self._save()
        return True, amount, streak

    # ------------------------------------------------------------------ bans
    def is_banned(self, user_id: int) -> bool:
        return bool(self.user(user_id).get("banned", False))

    async def ban_user(self, user_id: int) -> None:
        async with self._lock:
            self.user(user_id)["banned"] = True
            await self._save()

    async def unban_user(self, user_id: int) -> None:
        async with self._lock:
            self.user(user_id)["banned"] = False
            await self._save()

    # -------------------------------------------------------------- payments
    async def create_payment(self, user_id: int, method: str,
                             amount_taka: int, points: int,
                             trxid: str) -> int:
        async with self._lock:
            pid = int(self.data["next_payment_id"])
            self.data["next_payment_id"] = pid + 1
            self.data["payments"].append({
                "id": pid, "user_id": user_id, "method": method,
                "amount_taka": amount_taka, "points": points,
                "trxid": trxid, "status": "pending",
                "created_at": date.today().isoformat()})
            await self._save()
        return pid

    def list_pending_payments(self, limit: int = 10) -> list:
        return [p for p in self.data["payments"]
                if p["status"] == "pending"][:limit]

    async def decide_payment(self, payment_id: int, approve: bool,
                             admin_id: int) -> dict | None:
        """Approve (credits the points) or reject. A payment can only
        be decided once — a second tap returns None."""
        async with self._lock:
            for p in self.data["payments"]:
                if p["id"] == payment_id:
                    if p["status"] != "pending":
                        return None
                    p["status"] = "approved" if approve else "rejected"
                    p["decided_by"] = admin_id
                    if approve:
                        u = self.user(p["user_id"])
                        u["points"] = int(u["points"]) + int(p["points"])
                    await self._save()
                    return dict(p)
        return None

    # ------------------------------------------------------------------ misc
    def all_user_ids(self) -> list[int]:
        return [int(k) for k in self.data["users"]]

    def admin_stats(self) -> dict:
        users = self.data["users"]
        return {
            "users": len(users),
            "points": sum(int(u["points"]) for u in users.values()),
            "checks": sum(int(u.get("total_checks", 0))
                          for u in users.values()),
            "pending_payments": sum(
                1 for p in self.data["payments"]
                if p["status"] == "pending"),
            "banned": sum(1 for u in users.values() if u.get("banned")),
        }

    async def add_checks(self, user_id: int, n: int) -> None:
        async with self._lock:
            u = self.user(user_id)
            u["total_checks"] = int(u.get("total_checks", 0)) + n
            await self._save()
