# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
import base64
import io

from PIL import Image, ImageOps

from odoo import http
from odoo.http import request

from odoo.addons.portal.controllers.portal import CustomerPortal

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 50_000_000
MAX_NAME_LENGTH = 128


class ProfilePortal(CustomerPortal):
    """Reemplaza la portada del portal de Odoo por "Mi perfil"."""

    @http.route()
    def home(self, **kw):
        return request.redirect("/my/profile")

    @http.route(
        "/my/profile",
        type="http",
        auth="user",
        website=True,
        methods=["GET", "POST"],
        sitemap=False,
    )
    def profile(self, name=None, image=None, saved=None, **kw):
        partner = request.env.user.sudo().partner_id
        if request.httprequest.method != "POST":
            return self._render_profile(partner.name, saved=saved)

        name = (name or "").strip()
        if not name or len(name) > MAX_NAME_LENGTH:
            return self._render_profile(
                name, error="Ingresá un nombre de hasta 128 caracteres."
            )
        vals = {"name": name}
        if getattr(image, "filename", None):
            vals["image_1920"] = self._process_profile_image(image)
            if not vals["image_1920"]:
                return self._render_profile(
                    name,
                    error="No pudimos leer la foto. Usá una imagen JPG, PNG o WebP "
                    "de hasta 10 MB.",
                )
        partner.write(vals)
        return request.redirect("/my/profile?saved=1")

    def _render_profile(self, name, saved=None, error=None):
        return request.render(
            "pms_website.user_profile", {"name": name, "saved": saved, "error": error}
        )

    def _process_profile_image(self, upload):
        """Devuelve la foto en base64, enderezada, achicada y sin metadatos,
        o False si no es una imagen válida."""
        content = upload.stream.read(MAX_IMAGE_BYTES + 1)
        if not content or len(content) > MAX_IMAGE_BYTES:
            return False
        try:
            with Image.open(io.BytesIO(content)) as image:
                if (
                    image.format not in ("JPEG", "PNG", "WEBP")
                    or image.width * image.height > MAX_IMAGE_PIXELS
                ):
                    return False
                image = ImageOps.exif_transpose(image).convert("RGBA")
                image.thumbnail((1024, 1024))
                # JPEG no admite transparencia: se apoya sobre blanco.
                result = Image.new("RGB", image.size, "white")
                result.paste(image, mask=image.getchannel("A"))
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
            return False
        output = io.BytesIO()
        result.save(output, "JPEG", quality=88)
        return base64.b64encode(output.getvalue()).decode("ascii")
