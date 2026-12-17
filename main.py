"""Android entry point for python-for-android's webview bootstrap.
Starts the Tunebox server inside the app; the app window is a WebView showing it."""
import os

try:
    import certifi
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())  # HTTPS certificates on Android
except Exception:
    pass

import tunebox

tunebox.webbrowser.open = lambda *a, **k: None  # the app itself shows the page

try:  # only exists on Android
    from android.permissions import request_permissions, Permission
    from android.storage import primary_external_storage_path
    request_permissions([Permission.WRITE_EXTERNAL_STORAGE, Permission.READ_EXTERNAL_STORAGE])
    tunebox.OUT_DIR = os.path.join(primary_external_storage_path(), "Download", "Tunebox")
except Exception:
    pass

tunebox.DATA_DIR = os.path.join(os.getcwd(), "data")  # saved progress stays in the app's own folder
tunebox.serve(int(os.environ.get("PORT", 8000)))
