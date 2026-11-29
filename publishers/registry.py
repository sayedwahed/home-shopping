"""Publisher registry (system 12): the five official-API publishers."""

from publishers.base import Publisher


class BloggerPublisher(Publisher):
    name = "blogger"
    label = "Blogger"
    # NOTE: a plain BLOGGER_API_KEY was the old config here, but an API
    # key can only READ public Blogger data — it can never insert a
    # post. Writing requires OAuth 2.0 (see publishers/blogger.py for
    # the doc citation). The four vars below are the refresh-token
    # flow; the refresh token is minted once with
    # scripts/blogger_auth.py and stored as a GitHub secret.
    required_env = ["BLOGGER_CLIENT_ID", "BLOGGER_CLIENT_SECRET",
                    "BLOGGER_REFRESH_TOKEN", "BLOGGER_BLOG_ID"]

    def publish_draft(self, title, body, image_url=None, dry_run=True,
                      labels=None):
        """Publish (or dry-run) one Blogger post.

        Unlike the base class, a live call IS supported here: the
        owner enabled Blogger auto-publishing (top 3 new products a
        day, 2026-11-28). Live publishing still requires all four
        OAuth env vars and aborts with a clear error otherwise.
        """
        if not self.configured():
            return {
                "platform": self.name,
                "status": "disabled",
                "detail": "Missing credentials: %s"
                % ", ".join(self.missing_env()),
            }
        if dry_run:
            self._log_dry_run(title, body, image_url)
            return {
                "platform": self.name,
                "status": "dry_run",
                "detail": "Dry run only — nothing was published. "
                          "Recorded in logs/publish_dry_run.jsonl.",
            }
        import os
        from publishers.blogger import (
            BloggerApiError, exchange_refresh_token, insert_post)
        try:
            access_token = exchange_refresh_token(
                os.environ["BLOGGER_CLIENT_ID"],
                os.environ["BLOGGER_CLIENT_SECRET"],
                os.environ["BLOGGER_REFRESH_TOKEN"])
            post_id, url = insert_post(
                os.environ["BLOGGER_BLOG_ID"], access_token,
                title, body, labels=labels)
        except BloggerApiError as exc:
            return {
                "platform": self.name,
                "status": "error",
                "detail": str(exc),
            }
        return {
            "platform": self.name,
            "status": "published",
            "detail": url,
            "post_id": post_id,
            "url": url,
        }


class PinterestPublisher(Publisher):
    name = "pinterest"
    label = "Pinterest"
    # Live publishing uses the stored access token directly (minted
    # once via the OAuth flow in publishers/pinterest.py, after the
    # developer app is granted Standard access — see the playbook
    # section 11). The token lasts 30 days; refresh it with
    # exchange_refresh_token() and store the new value as the secret.
    required_env = ["PINTEREST_ACCESS_TOKEN", "PINTEREST_BOARD_ID"]

    def publish_draft(self, title, body, image_url=None, dry_run=True,
                      link=None):
        """Publish (or dry-run) one pin.

        Unlike the base class, a live call IS supported here: the
        owner approved building the Pinterest auto-publishing
        pipeline (5 pins/day from the playbook templates, 2026-11-29).
        Live publishing still requires both env vars plus the
        affiliate link, and aborts with a clear error otherwise.
        The pin image is the product's own AliExpress image URL and
        the destination link is the product's own s.click link —
        passed as separate API fields (never "Save from URL").
        """
        if not self.configured():
            return {
                "platform": self.name,
                "status": "disabled",
                "detail": "Missing credentials: %s"
                % ", ".join(self.missing_env()),
            }
        if dry_run:
            self._log_dry_run(title, body, image_url)
            return {
                "platform": self.name,
                "status": "dry_run",
                "detail": "Dry run only — nothing was published. "
                          "Recorded in logs/publish_dry_run.jsonl.",
            }
        if not (link or "").strip():
            return {
                "platform": self.name,
                "status": "error",
                "detail": "Missing pin link: a pin needs the "
                          "product's affiliate link as its "
                          "destination.",
            }
        import os
        from publishers.pinterest import PinterestApiError, create_pin
        try:
            pin_id, url = create_pin(
                os.environ["PINTEREST_ACCESS_TOKEN"],
                os.environ["PINTEREST_BOARD_ID"],
                title, body, link, image_url)
        except PinterestApiError as exc:
            return {
                "platform": self.name,
                "status": "error",
                "detail": str(exc),
            }
        return {
            "platform": self.name,
            "status": "published",
            "detail": url,
            "pin_id": pin_id,
            "url": url,
        }


class TikTokPublisher(Publisher):
    name = "tiktok"
    label = "TikTok"
    required_env = ["TIKTOK_ACCESS_TOKEN"]


class YouTubePublisher(Publisher):
    name = "youtube"
    label = "YouTube"
    required_env = ["YOUTUBE_API_KEY", "YOUTUBE_CHANNEL_ID"]


class XPublisher(Publisher):
    name = "x"
    label = "X (Twitter)"
    required_env = ["X_API_KEY", "X_API_SECRET",
                    "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET"]


ALL_PUBLISHERS = [
    BloggerPublisher(),
    PinterestPublisher(),
    TikTokPublisher(),
    YouTubePublisher(),
    XPublisher(),
]


def get_publisher(name):
    for pub in ALL_PUBLISHERS:
        if pub.name == name:
            return pub
    return None


def status_list():
    """[{name, label, status, missing_env}] for the admin page."""
    return [{
        "name": pub.name,
        "label": pub.label,
        "status": pub.status(),
        "missing_env": pub.missing_env(),
    } for pub in ALL_PUBLISHERS]
