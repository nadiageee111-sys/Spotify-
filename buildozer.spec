[app]
title = Tunebox
package.name = tunebox
package.domain = org.tunebox
source.dir = .
source.include_exts = py
version = 0.1
requirements = python3,yt-dlp,certifi,openssl,android
orientation = portrait
android.permissions = INTERNET,WRITE_EXTERNAL_STORAGE,READ_EXTERNAL_STORAGE
android.api = 34
android.minapi = 24
android.archs = arm64-v8a
android.accept_sdk_license = True
p4a.bootstrap = webview
p4a.port = 8000

[buildozer]
log_level = 2
warn_on_root = 1
