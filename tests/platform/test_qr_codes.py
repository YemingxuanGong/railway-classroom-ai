from app.platform.qr_codes import build_exhibit_url, build_qr_svg


def test_exhibit_url_uses_fixed_public_base_without_double_slash():
    assert build_exhibit_url(
        "https://railway-classroom-ai.onrender.com/",
        "hunan-demo",
        "traction-basics",
    ) == "https://railway-classroom-ai.onrender.com/exhibit/hunan-demo/traction-basics"


def test_exhibit_qr_is_scannable_svg_document():
    svg = build_qr_svg(
        "https://railway-classroom-ai.onrender.com/exhibit/hunan-demo/traction-basics"
    )

    assert svg.startswith("<svg")
    assert "</svg>" in svg
    assert len(svg) > 500
