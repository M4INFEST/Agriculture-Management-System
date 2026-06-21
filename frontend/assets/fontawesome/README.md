# FontAwesome 6.4.0 Self-Hosted Setup

This directory contains the self-hosted FontAwesome 6.4.0 Free edition to eliminate CDN tracking prevention blocks and improve privacy.

## Setup Instructions

1. Download FontAwesome 6.4.0 Free from: https://use.fontawesome.com/releases/v6.4.0/fontawesome-free-6.4.0-web.zip

2. Extract the ZIP file

3. Copy the following files from the extracted archive to this directory:
   - `css/all.min.css` → `css/all.min.css`
   - `webfonts/*` → `webfonts/` (all font files)

4. The structure should look like:
   ```
   assets/
   └── fontawesome/
       ├── css/
       │   └── all.min.css
       └── webfonts/
           ├── fa-brands-400.eot
           ├── fa-brands-400.svg
           ├── fa-brands-400.ttf
           ├── fa-brands-400.woff
           ├── fa-brands-400.woff2
           ├── fa-regular-400.eot
           ├── fa-regular-400.svg
           ├── fa-regular-400.ttf
           ├── fa-regular-400.woff
           ├── fa-regular-400.woff2
           ├── fa-solid-900.eot
           ├── fa-solid-900.svg
           ├── fa-solid-900.ttf
           ├── fa-solid-900.woff
           ├── fa-solid-900.woff2
           ├── fa-v4compatibility.eot
           ├── fa-v4compatibility.svg
           ├── fa-v4compatibility.ttf
           ├── fa-v4compatibility.woff
           └── fa-v4compatibility.woff2
   ```

5. Verify the CSS file can find the webfonts by checking that the relative paths in `all.min.css` are correct.

## Benefits

✅ Eliminates CDN dependency
✅ No tracking prevention blocks
✅ Faster loading (local files)
✅ Works offline
✅ Better performance on high-latency networks
