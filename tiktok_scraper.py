"""
TikTok scraper menggunakan Scrapling.
Scrape public profile dan video data tanpa login.
"""

import json
import time
import re
from dataclasses import dataclass, asdict
from typing import Optional

try:
    from scrapling.fetchers import StealthyFetcher, DynamicFetcher
    from scrapling import Adaptor
except ImportError:
    raise ImportError("Install dulu: pip install 'scrapling[fetchers]' && scrapling install")


@dataclass
class TikTokProfile:
    username: str
    nickname: str
    bio: str
    followers: str
    following: str
    likes: str
    verified: bool
    avatar_url: str


@dataclass
class TikTokVideo:
    video_id: str
    description: str
    likes: str
    comments: str
    shares: str
    views: str
    url: str


class TikTokScraper:
    BASE_URL = "https://www.tiktok.com"

    def __init__(self, use_dynamic: bool = False):
        """
        use_dynamic=True  -> pakai Playwright (lebih lambat, lebih andal untuk JS berat)
        use_dynamic=False -> pakai StealthyFetcher (lebih cepat)
        """
        self.use_dynamic = use_dynamic

    def _fetch(self, url: str) -> Optional[Adaptor]:
        try:
            if self.use_dynamic:
                fetcher = DynamicFetcher()
                page = fetcher.fetch(url, wait=3000)
            else:
                page = StealthyFetcher.fetch(url)
            return page
        except Exception as e:
            print(f"[ERROR] Gagal fetch {url}: {e}")
            return None

    def _extract_json_data(self, page: Adaptor) -> Optional[dict]:
        """Ambil data dari script tag __UNIVERSAL_DATA_FOR_REHYDRATION__ milik TikTok."""
        script = page.find("script", {"id": "__UNIVERSAL_DATA_FOR_REHYDRATION__"})
        if not script:
            # Fallback: cari di semua script tag
            for s in page.css("script"):
                if "__UNIVERSAL_DATA_FOR_REHYDRATION__" in (s.attrib.get("id", "")):
                    script = s
                    break
        if script:
            try:
                return json.loads(script.text)
            except (json.JSONDecodeError, TypeError):
                pass
        return None

    def get_profile(self, username: str) -> Optional[TikTokProfile]:
        """Scrape informasi public profile TikTok."""
        username = username.lstrip("@")
        url = f"{self.BASE_URL}/@{username}"
        print(f"[INFO] Fetching profile: {url}")

        page = self._fetch(url)
        if not page:
            return None

        data = self._extract_json_data(page)
        if data:
            profile = self._parse_profile_from_json(data, username)
            if profile:
                return profile

        # Fallback: scrape dari HTML langsung
        return self._parse_profile_from_html(page, username)

    def _parse_profile_from_json(self, data: dict, username: str) -> Optional[TikTokProfile]:
        try:
            # Navigasi struktur JSON TikTok
            webapp = data.get("__DEFAULT_SCOPE__", {})
            user_data = (
                webapp.get("webapp.user-detail", {})
                .get("userInfo", {})
            )
            if not user_data:
                return None

            user = user_data.get("user", {})
            stats = user_data.get("stats", {})

            return TikTokProfile(
                username=user.get("uniqueId", username),
                nickname=user.get("nickname", ""),
                bio=user.get("signature", ""),
                followers=self._format_number(stats.get("followerCount", 0)),
                following=self._format_number(stats.get("followingCount", 0)),
                likes=self._format_number(stats.get("heartCount", 0)),
                verified=user.get("verified", False),
                avatar_url=user.get("avatarLarger", ""),
            )
        except (KeyError, TypeError):
            return None

    def _parse_profile_from_html(self, page: Adaptor, username: str) -> Optional[TikTokProfile]:
        """Fallback: parse HTML langsung jika JSON tidak tersedia."""
        try:
            nickname = page.css('h1[data-e2e="user-title"]').first
            bio = page.css('h2[data-e2e="user-bio"]').first
            followers = page.css('[data-e2e="followers-count"]').first
            following = page.css('[data-e2e="following-count"]').first
            likes = page.css('[data-e2e="likes-count"]').first
            avatar = page.css('img[class*="avatar"]').first

            return TikTokProfile(
                username=username,
                nickname=nickname.text if nickname else "",
                bio=bio.text if bio else "",
                followers=followers.text if followers else "0",
                following=following.text if following else "0",
                likes=likes.text if likes else "0",
                verified=bool(page.css('[data-e2e="user-verified"]')),
                avatar_url=avatar.attrib.get("src", "") if avatar else "",
            )
        except Exception as e:
            print(f"[WARN] HTML parsing gagal: {e}")
            return None

    def get_videos(self, username: str, max_videos: int = 20) -> list[TikTokVideo]:
        """Scrape daftar video dari public profile."""
        username = username.lstrip("@")
        url = f"{self.BASE_URL}/@{username}"
        print(f"[INFO] Fetching videos dari: {url}")

        # Video membutuhkan JS rendering
        if not self.use_dynamic:
            print("[WARN] Video list perlu JavaScript. Coba dengan use_dynamic=True jika hasilnya kosong.")

        page = self._fetch(url)
        if not page:
            return []

        data = self._extract_json_data(page)
        if data:
            videos = self._parse_videos_from_json(data, username)
            if videos:
                return videos[:max_videos]

        return self._parse_videos_from_html(page, username, max_videos)

    def _parse_videos_from_json(self, data: dict, username: str) -> list[TikTokVideo]:
        videos = []
        try:
            webapp = data.get("__DEFAULT_SCOPE__", {})
            items = (
                webapp.get("webapp.video-detail", {})
                .get("itemInfo", {})
                .get("itemStruct", {})
            )
            # Untuk halaman profile, cari di itemList
            item_list = webapp.get("webapp.user-post", {}).get("itemList", [])
            if not item_list and items:
                item_list = [items]

            for item in item_list:
                stats = item.get("stats", {})
                video_id = item.get("id", "")
                videos.append(TikTokVideo(
                    video_id=video_id,
                    description=item.get("desc", ""),
                    likes=self._format_number(stats.get("diggCount", 0)),
                    comments=self._format_number(stats.get("commentCount", 0)),
                    shares=self._format_number(stats.get("shareCount", 0)),
                    views=self._format_number(stats.get("playCount", 0)),
                    url=f"https://www.tiktok.com/@{username}/video/{video_id}",
                ))
        except (KeyError, TypeError):
            pass
        return videos

    def _parse_videos_from_html(self, page: Adaptor, username: str, max_videos: int) -> list[TikTokVideo]:
        """Fallback: parse video cards dari HTML."""
        videos = []
        try:
            cards = page.css('[data-e2e="user-post-item"]')
            for card in cards[:max_videos]:
                link = card.css("a").first
                video_url = link.attrib.get("href", "") if link else ""
                video_id = video_url.split("/")[-1] if video_url else ""
                desc = card.css('[data-e2e="video-desc"]').first

                videos.append(TikTokVideo(
                    video_id=video_id,
                    description=desc.text if desc else "",
                    likes="N/A",
                    comments="N/A",
                    shares="N/A",
                    views="N/A",
                    url=video_url,
                ))
        except Exception as e:
            print(f"[WARN] HTML video parsing gagal: {e}")
        return videos

    def get_video_detail(self, video_url: str) -> Optional[TikTokVideo]:
        """Scrape detail satu video spesifik."""
        print(f"[INFO] Fetching video: {video_url}")
        page = self._fetch(video_url)
        if not page:
            return None

        data = self._extract_json_data(page)
        if data:
            videos = self._parse_videos_from_json(data, "")
            if videos:
                return videos[0]

        return None

    @staticmethod
    def _format_number(num) -> str:
        try:
            n = int(num)
            if n >= 1_000_000:
                return f"{n/1_000_000:.1f}M"
            if n >= 1_000:
                return f"{n/1_000:.1f}K"
            return str(n)
        except (ValueError, TypeError):
            return str(num)


def main():
    import argparse

    parser = argparse.ArgumentParser(description="TikTok Scraper menggunakan Scrapling")
    parser.add_argument("username", help="Username TikTok (contoh: @username atau username)")
    parser.add_argument("--videos", action="store_true", help="Tampilkan daftar video")
    parser.add_argument("--max", type=int, default=10, help="Jumlah maksimal video (default: 10)")
    parser.add_argument("--dynamic", action="store_true", help="Gunakan DynamicFetcher (Playwright)")
    parser.add_argument("--json", action="store_true", help="Output dalam format JSON")
    args = parser.parse_args()

    scraper = TikTokScraper(use_dynamic=args.dynamic)

    print(f"\n{'='*50}")
    print(f"  TikTok Scraper - @{args.username.lstrip('@')}")
    print(f"{'='*50}\n")

    # Scrape profile
    profile = scraper.get_profile(args.username)
    if profile:
        if args.json:
            print(json.dumps(asdict(profile), indent=2, ensure_ascii=False))
        else:
            print(f"Username  : @{profile.username}")
            print(f"Nama      : {profile.nickname}")
            print(f"Bio       : {profile.bio}")
            print(f"Followers : {profile.followers}")
            print(f"Following : {profile.following}")
            print(f"Likes     : {profile.likes}")
            print(f"Verified  : {'Ya' if profile.verified else 'Tidak'}")
    else:
        print("[ERROR] Gagal mengambil data profile.")

    # Scrape videos jika diminta
    if args.videos:
        print(f"\n--- Video Terbaru (maks {args.max}) ---\n")
        videos = scraper.get_videos(args.username, max_videos=args.max)
        if videos:
            if args.json:
                print(json.dumps([asdict(v) for v in videos], indent=2, ensure_ascii=False))
            else:
                for i, v in enumerate(videos, 1):
                    print(f"{i}. {v.description[:60] or '(no description)'}...")
                    print(f"   Views: {v.views} | Likes: {v.likes} | Comments: {v.comments}")
                    print(f"   URL: {v.url}\n")
        else:
            print("Tidak ada video ditemukan. Coba gunakan --dynamic untuk JavaScript rendering.")


if __name__ == "__main__":
    main()
