
# NovaCMS Ultimate Edition (Animations + Advanced Design)

Everything is editable from Admin — including **animations**, **image aspect/sizes**, **text sizing**, **card layouts**, and **cropping**.

## Quick Start
```bash
pip install -r requirements.txt
cp .env.example .env
python app.py
```
Open:
- Public: `http://127.0.0.1:8000/`
- Admin: `http://127.0.0.1:8000/admin/login` → `admin/admin` (also editor/editor, viewer/viewer)
- Donate: `http://127.0.0.1:8000/donate`
- Blog: `http://127.0.0.1:8000/blog` (RSS: `/blog/feed.xml`)
- Analytics: `http://127.0.0.1:8000/admin/analytics`
- SEO: `robots.txt`, `sitemap.xml`

## New in Ultimate
- **Animations** (AOS): per‑section `type`, `delay`, `duration`
- **Card layouts**: `grid-2`, `grid-3`, `grid-4`, `carousel` (Swiper.js)
- **Image aspect**: `1:1`, `4:3`, `16:9`, `21:9`, `3:4`
- **Text styling**: title/body size, align, weight
- **Hero variants**: `left-image`, `right-image`, `background`, `minimal`
- **Media cropping**: Cropper.js UI + Pillow server crop → saved as new media
- **Logo control**: `snippet('site.logo_url')` for navbar logo (upload via Media and set URL in Snippets)

## Notes
- No DB migrations needed — all design options live in `PageSection.content_json`.
- If you run in Docker, DB is mounted in `/app/data` (`DATABASE_URL=sqlite:///data/site.db`).
