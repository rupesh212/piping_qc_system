"""QR code generation service for ISO drawings and pipe spools (SVG output)."""
import io

import qrcode
from qrcode.image.svg import SvgPathImage


def generate_qr_svg(payload: str, box_size: int = 10, border: int = 2) -> bytes:
    """Render a crisp, dependency-free SVG QR code for the given payload string."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box_size,
        border=border,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(image_factory=SvgPathImage)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue()
