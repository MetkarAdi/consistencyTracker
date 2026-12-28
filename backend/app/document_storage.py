"""Persistent original-document storage using the configured Supabase bucket."""
from time import sleep
from urllib.parse import quote
import httpx
from fastapi import HTTPException
from app.config import get_settings


def storage_request(method, bucket, path, *, content=None, content_type=None):
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(503, "Document storage is not configured.")
    prefix = "/storage/v1/object/authenticated/" if method == "GET" else "/storage/v1/object/"
    url = (settings.supabase_url.rstrip("/") + prefix +
           quote(bucket, safe="") + "/" + quote(path, safe="/"))
    headers = {"apikey": settings.supabase_service_role_key,
               "Authorization": "Bearer " + settings.supabase_service_role_key}
    if content_type:
        headers.update({"Content-Type": content_type, "x-upsert": "true"})
    for attempt in range(3):
        try:
            response = httpx.request(method, url, headers=headers, content=content, timeout=60)
            if response.is_success:
                return response.content
            if response.status_code < 500 and response.status_code != 429:
                break
        except httpx.HTTPError:
            pass
        if attempt < 2:
            sleep(2 ** attempt)
    raise HTTPException(503, "Document storage is temporarily unavailable.")


def store_original(user, fingerprint, data, content_type):
    bucket = get_settings().supabase_storage_bucket
    path = f"{user}/{fingerprint}"
    storage_request("POST", bucket, path, content=data, content_type=content_type)
    return {"storage_backend": "supabase", "bucket": bucket, "object_path": path, "content": None,
            "content_type": content_type}
