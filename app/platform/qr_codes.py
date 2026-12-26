"""为已发布展项生成可打印的公开扫码地址和 SVG 二维码。"""

from __future__ import annotations

import qrcode
from qrcode.image.svg import SvgPathImage


def build_exhibit_url(base_url: str, org_slug: str, exhibit_slug: str) -> str:
    return f"{base_url.rstrip('/')}/exhibit/{org_slug}/{exhibit_slug}"


def build_qr_svg(target_url: str) -> str:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(target_url)
    qr.make(fit=True)
    image = qr.make_image(image_factory=SvgPathImage)
    rendered = image.to_string(encoding="utf-8")
    return rendered.decode("utf-8") if isinstance(rendered, bytes) else rendered
