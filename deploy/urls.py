"""URLs for the Docker image: the app's own URLs plus /media/.

comsc4/urls.py serves uploaded files only when DEBUG is on. In the container
DEBUG is off, so serve MEDIA_ROOT (in the data volume) here instead.
"""
from django.conf import settings
from django.urls import re_path

from comsc4 import urls as app_urls
from core.view_helpers import safe_media_serve

urlpatterns = [
    *app_urls.urlpatterns,
    re_path(r'^media/(?P<path>.*)$', safe_media_serve, {'document_root': settings.MEDIA_ROOT}),
]

# Keep any custom error views the app defines.
for _name in ('handler400', 'handler403', 'handler404', 'handler500'):
    if hasattr(app_urls, _name):
        globals()[_name] = getattr(app_urls, _name)
