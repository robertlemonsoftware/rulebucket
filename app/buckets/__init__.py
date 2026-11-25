"""Rule Bucket: hosts open a bucket, players add slips by code or QR, the host draws."""

from app.buckets.host import bp as host_bp
from app.buckets.play import bp as play_bp

__all__ = ["host_bp", "play_bp"]
