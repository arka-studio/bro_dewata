"""Homepage-only SEO copy and navigation reinforcement.

Wraps the existing homepage handler and injects static editorial content into
the rendered HTML. No homepage data loaders, booking flows, or database
queries are changed.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse

from app.routes import public_home_structured_data_patch

SEO_CONTENT_MARKER = "homepage-seo-content-v1"

SEO_CONTENT_HTML = f"""
<style>
  .home-seo-link {{ color: var(--green-dark); font-weight: 800; text-decoration: underline; text-decoration-thickness: 1px; text-underline-offset: 3px; }}
  .home-seo-link:hover {{ color: var(--green); }}
  .home-seo-copy {{ max-width: 900px; margin: 40px auto 0; }}
</style>
<section id="bali-travel-services" class="section white" data-home-seo-content="{SEO_CONTENT_MARKER}">
  <div class="container">
    <div class="section-head">
      <div>
        <p class="eyebrow">Plan Your Bali Trip</p>
        <h2 class="section-title">Travel Bali with Flexible Transport, Experiences &amp; Tours</h2>
      </div>
    </div>
    <div class="grid grid-3">
      <article class="info-card">
        <h3 class="card-title">Ubud</h3>
        <p class="card-copy">Ubud is a natural choice for travelers looking for Bali's cultural side, with rice terraces, temples, local arts, and a quieter inland atmosphere. A private trip to Ubud gives you more flexibility to combine sightseeing, dining, and stops along the way. For travelers arriving through Ngurah Rai International Airport, you can <a class="home-seo-link" href="/transportation/airport-transfer/ubud">book an airport transfer to Ubud</a> before your journey begins.</p>
      </article>
      <article class="info-card">
        <h3 class="card-title">Uluwatu</h3>
        <p class="card-copy">Uluwatu is known for its dramatic southern coastline, cliffside scenery, and the famous temple area. It works well as part of a private Bali day trip when you want to combine coastal stops with an evening sunset experience. A private vehicle and driver can make it easier to keep the itinerary comfortable while moving between destinations without following a fixed group schedule. Travelers heading to Uluwatu after landing at DPS can <a class="home-seo-link" href="/transportation/airport-transfer/uluwatu">arrange a private airport transfer to Uluwatu</a> as part of their arrival plan.</p>
      </article>
      <article class="info-card">
        <h3 class="card-title">Seminyak</h3>
        <p class="card-copy">Seminyak offers a different side of Bali, with beaches, restaurants, cafés, shopping, and an easy connection to other popular areas in the south. It can be a convenient base for a Bali holiday or a stop during a wider island itinerary. If you are arriving at DPS airport, our <a class="home-seo-link" href="/transportation/airport-transfer/seminyak">private transfer to Seminyak</a> provides a direct way to continue from the airport to your accommodation.</p>
      </article>
    </div>

    <div class="home-seo-copy">
      <h3 class="card-title">Private Driver Bali for Flexible Day Trips</h3>
      <p class="section-copy">For travelers who want more control over their schedule, a <strong>private driver Bali</strong> service can be a practical way to explore several places in one day. Instead of relying on a fixed group itinerary, you can arrange hotel pickup, travel between destinations, and return or drop-off around the areas included in your plan. This is especially useful for Bali day trips where the best route depends on where you are staying and which experiences you want to combine. Bro Dewata also provides private transportation for airport journeys, so your airport arrival and your sightseeing plans can be arranged as part of the same Bali trip.</p>

      <h3 class="card-title">Bali Tour Packages and Curated Experiences</h3>
      <p class="section-copy">A private transfer is different from a <strong>Bali tour package</strong>. Transportation focuses on getting you where you need to go with a private vehicle and driver, while curated packages can combine destinations, activities, and an itinerary into a more complete travel experience. Browse our <a class="home-seo-link" href="/packages">Bali tour packages</a> when you prefer a planned experience, or explore <a class="home-seo-link" href="/transportation/airport-transfer">Bali airport transfer</a> when your immediate need is a private journey from Ngurah Rai International Airport. This gives travelers the option to choose the level of planning that fits their trip.</p>
    </div>
  </div>
</section>
"""


def inject_homepage_seo_content(page_html: str) -> str:
    """Inject content and navigation once, preserving all existing markup."""
    if SEO_CONTENT_MARKER in page_html:
        return page_html

    updated = page_html
    anchor = '<a class="nav-link" href="/packages">Packages</a>'
    desktop_insert = '<a class="nav-link" href="/transportation/airport-transfer">Airport Transfer</a>\n        ' + anchor
    if anchor in updated:
        updated = updated.replace(anchor, desktop_insert, 1)
    if anchor in updated:
        mobile_insert = '<a class="nav-link" href="/transportation/airport-transfer">Airport Transfer</a>\n      ' + anchor
        updated = updated.replace(anchor, mobile_insert, 1)

    if "</main>" in updated:
        updated = updated.replace("</main>", SEO_CONTENT_HTML + "\n</main>", 1)
    elif "</body>" in updated:
        updated = updated.replace("</body>", SEO_CONTENT_HTML + "\n</body>", 1)
    return updated


async def homepage_seo_content_patch(request: Request):
    """Render the existing homepage, then apply only presentation changes."""
    response = await public_home_structured_data_patch.homepage_structured_data_patch(request)
    body = getattr(response, "body", b"")
    if not body:
        return response
    page_html = body.decode("utf-8") if isinstance(body, (bytes, bytearray)) else str(body)
    content = inject_homepage_seo_content(page_html)
    headers = dict(response.headers)
    headers.pop("content-length", None)
    return HTMLResponse(content=content, status_code=response.status_code, headers=headers)


def install_homepage_seo_content_patch(app: FastAPI) -> None:
    """Register exactly one homepage wrapper on the already-built app."""
    if getattr(app.state, "homepage_seo_content_installed", False):
        return
    app.add_api_route("/", homepage_seo_content_patch, response_class=HTMLResponse, tags=["Pages"])
    app.router.routes.insert(0, app.router.routes.pop())
    app.state.homepage_seo_content_installed = True
