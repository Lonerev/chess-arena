import json
import os
import uuid

DATA_FILE = "chess_data.json"
ADMIN_IDS = {"6547342820"}


class Storage:
    def __init__(self, path: str = DATA_FILE):
        self.path = path
        self.profiles: dict[str, dict] = {}
        self.challenges: dict[str, dict] = {}
        self.rooms: dict[str, dict] = {}
        self.load()

    def load(self):
        if os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                    self.profiles = raw.get("profiles", {})
                    self.challenges = raw.get("challenges", {})
            except Exception:
                pass

    def save(self):
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(
                    {"profiles": self.profiles, "challenges": self.challenges},
                    f,
                    ensure_ascii=False,
                    indent=2,
                )
            os.replace(tmp, self.path)
        except Exception:
            pass

    def ensure_profile(self, user_id: str, name: str = "Игрок", username: str = "", photo_url: str = "") -> dict:
        uid = str(user_id)
        p = self.profiles.get(uid)
        if not p:
            p = {
                "id": uid,
                "name": name or "Игрок",
                "username": username.lstrip("@") if username else "",
                "photo_url": photo_url or "",
                "rating": 1200,
                "games": 0,
                "wins": 0,
                "losses": 0,
                "draws": 0,
                "friends": [],
                "recent_games": [],
                "banned": False,
            }
            self.profiles[uid] = p
            self.save()
        else:
            changed = False
            if name and name != "Игрок" and p.get("name") != name:
                p["name"] = name
                changed = True
            if username and p.get("username") != username.lstrip("@"):
                p["username"] = username.lstrip("@")
                changed = True
            if photo_url and p.get("photo_url") != photo_url:
                p["photo_url"] = photo_url
                changed = True
            if changed:
                self.save()
        out = dict(p)
        out["is_admin"] = uid in ADMIN_IDS
        return out

    def adjust_stats(
        self,
        target_id: str,
        rating: int | None = None,
        games_delta: int = 0,
        wins_delta: int = 0,
        losses_delta: int = 0,
        draws_delta: int = 0,
        banned: bool | None = None,
        reset_stats: bool = False,
    ) -> dict:
        p = self.ensure_profile(target_id)
        raw = self.profiles[str(target_id)]
        if reset_stats:
            raw["games"] = 0
            raw["wins"] = 0
            raw["losses"] = 0
            raw["draws"] = 0
            raw["recent_games"] = []
        if rating is not None:
            raw["rating"] = max(100, min(3500, int(rating)))
        if games_delta:
            raw["games"] = max(0, int(raw.get("games", 0)) + int(games_delta))
        if wins_delta:
            raw["wins"] = max(0, int(raw.get("wins", 0)) + int(wins_delta))
        if losses_delta:
            raw["losses"] = max(0, int(raw.get("losses", 0)) + int(losses_delta))
        if draws_delta:
            raw["draws"] = max(0, int(raw.get("draws", 0)) + int(draws_delta))
        if banned is not None:
            raw["banned"] = bool(banned)
        self.save()
        return self.ensure_profile(target_id)

    def link_friends(self, a_id: str, b_id: str):
        if not a_id or not b_id or a_id == b_id:
            return
        pa = self.profiles.get(str(a_id)) or self.ensure_profile(a_id)
        pb = self.profiles.get(str(b_id)) or self.ensure_profile(b_id)
        pa_raw = self.profiles[str(a_id)]
        pb_raw = self.profiles[str(b_id)]
        if not any(f["id"] == str(b_id) for f in pa_raw["friends"]):
            pa_raw["friends"].append({"id": str(b_id), "name": pb["name"], "username": pb["username"]})
        if not any(f["id"] == str(a_id) for f in pb_raw["friends"]):
            pb_raw["friends"].append({"id": str(a_id), "name": pa["name"], "username": pa["username"]})
        self.save()

    def ensure_room(self, room_id: str, tc: str = "3|2") -> dict:
        return self.rooms.setdefault(
            room_id,
            {
                "id": room_id,
                "tc": tc,
                "players": {"w": None, "b": None},
                "lastMove": None,
                "moveSeq": 0,
                "turn": "w",
            },
        )

    def new_challenge(self, from_id: str, to_id: str, tc: str) -> dict:
        sender = self.ensure_profile(from_id)
        resolved_to = str(to_id).strip().lstrip("@")
        if resolved_to not in self.profiles:
            for pid, prof in self.profiles.items():
                if prof.get("username", "").lower() == resolved_to.lower():
                    resolved_to = pid
                    break
        self.ensure_profile(resolved_to, name=f"Игрок {resolved_to}")
        self.link_friends(str(from_id), resolved_to)
        room_id = f"r-{uuid.uuid4().hex[:7]}"
        self.ensure_room(room_id, tc)
        ch_id = f"ch-{uuid.uuid4().hex[:8]}"
        ch = {
            "id": ch_id,
            "from_id": str(from_id),
            "from_name": sender["name"],
            "to_id": resolved_to,
            "tc": tc,
            "room_id": room_id,
            "status": "pending",
        }
        self.challenges[ch_id] = ch
        self.save()
        return ch
