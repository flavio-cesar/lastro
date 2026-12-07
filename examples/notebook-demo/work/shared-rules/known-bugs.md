# Known bugs

- The local preview of kiln-site caches images: after you change one, restart the preview server.
- harvest-board tests fail at midnight UTC because of the date fixture; run them again after 00:05.
- The hosting CLI asks for a login in every new terminal; that is expected, not a broken key.
