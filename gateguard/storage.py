import logging
import mimetypes
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from cloudinary import api as cloudinary_api
from cloudinary_storage.storage import MediaCloudinaryStorage

logger = logging.getLogger(__name__)


class CloudinaryOrLocalStorage(MediaCloudinaryStorage):
    """Try Cloudinary first; fall back to DB-backed + local media storage when Cloudinary is unavailable."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._fallback_storage = FileSystemStorage(
            location=str(settings.MEDIA_ROOT),
            base_url=settings.MEDIA_URL,
        )
        self._use_cloudinary = self._cloudinary_available()

    def _cloudinary_available(self):
        try:
            cloudinary_api.ping()
            return True
        except Exception:
            logger.warning("Cloudinary ping failed; using persistent DB media storage")
            return False

    def _normalize_name(self, name):
        return (name or "").lstrip("/").replace("\\", "/")

    def _get_db_model(self):
        from accounts.models import StoredMediaFile
        return StoredMediaFile

    def _save_to_db_and_local(self, name, content):
        normalized = self._normalize_name(name)
        if hasattr(content, "seek"):
            try:
                content.seek(0)
            except Exception:
                pass
        raw_bytes = content.read()
        if isinstance(raw_bytes, str):
            raw_bytes = raw_bytes.encode("utf-8")

        content_type = getattr(content, "content_type", None) or mimetypes.guess_type(normalized)[0] or "application/octet-stream"

        try:
            StoredMediaFile = self._get_db_model()
            StoredMediaFile.objects.update_or_create(
                name=normalized,
                defaults={
                    "content": raw_bytes,
                    "content_type": content_type,
                    "size": len(raw_bytes),
                },
            )
        except Exception:
            logger.exception("DB media storage save failed for %s", normalized)

        # Best-effort local write too
        try:
            self._fallback_storage._save(normalized, ContentFile(raw_bytes))
        except Exception:
            pass

        return normalized

    def _save(self, name, content):
        if not self._use_cloudinary:
            return self._save_to_db_and_local(name, content)
        try:
            return super()._save(name, content)
        except Exception:
            logger.exception("Cloudinary upload failed; falling back to DB media storage")
            return self._save_to_db_and_local(name, content)

    def _open(self, name, mode="rb"):
        normalized = self._normalize_name(name)
        if self._use_cloudinary:
            try:
                return super()._open(normalized, mode)
            except Exception:
                pass

        try:
            StoredMediaFile = self._get_db_model()
            obj = StoredMediaFile.objects.filter(name=normalized).first()
            if obj is not None:
                return ContentFile(bytes(obj.content), name=normalized)
        except Exception:
            pass

        return self._fallback_storage._open(normalized, mode)

    def exists(self, name):
        normalized = self._normalize_name(name)
        try:
            StoredMediaFile = self._get_db_model()
            if StoredMediaFile.objects.filter(name=normalized).exists():
                return True
        except Exception:
            pass

        if self._fallback_storage.exists(normalized):
            return True

        if not self._use_cloudinary:
            return False
        try:
            return super().exists(normalized)
        except Exception:
            return False

    def url(self, name):
        normalized = self._normalize_name(name)
        media_prefix = settings.MEDIA_URL.rstrip("/")
        local_url = f"{media_prefix}/{normalized}"

        try:
            StoredMediaFile = self._get_db_model()
            if StoredMediaFile.objects.filter(name=normalized).exists():
                return local_url
        except Exception:
            pass

        if self._fallback_storage.exists(normalized) or not self._use_cloudinary:
            return local_url

        try:
            return super().url(normalized)
        except Exception:
            return local_url

    def delete(self, name):
        normalized = self._normalize_name(name)
        if self._use_cloudinary:
            try:
                super().delete(normalized)
            except Exception:
                pass
        try:
            StoredMediaFile = self._get_db_model()
            StoredMediaFile.objects.filter(name=normalized).delete()
        except Exception:
            pass
        try:
            self._fallback_storage.delete(normalized)
        except Exception:
            pass

    def size(self, name):
        normalized = self._normalize_name(name)
        try:
            StoredMediaFile = self._get_db_model()
            obj = StoredMediaFile.objects.filter(name=normalized).only("size").first()
            if obj is not None:
                return obj.size
        except Exception:
            pass

        if self._fallback_storage.exists(normalized):
            return self._fallback_storage.size(normalized)

        if self._use_cloudinary:
            try:
                return super().size(normalized)
            except Exception:
                pass
        return 0
