import io
import zipfile

import pytest

pytestmark = pytest.mark.docker_required


@pytest.mark.parametrize("path, mount", [
    ("/whats-new", 'id="whatsNew"'),
    ("/ai", 'href="/ai/skill.zip"'),
])
def test_page_renders_for_a_user(profile_client, path, mount):
    res = profile_client.get(path)
    assert res.status_code == 200
    assert mount in res.text


def test_navbar_links_the_new_pages(profile_client):
    page = profile_client.get("/profile/").text
    assert 'href="/whats-new"' in page
    assert 'id="whatsNewDot"' in page
    assert 'href="/ai"' in page
    assert "featureHints.bundle.js" in page


def test_pages_redirect_an_anonymous_visitor(anon_client):
    for path in ("/whats-new", "/ai", "/ai/skill.zip"):
        res = anon_client.get(path, follow_redirects=False)
        assert res.status_code in (302, 307), path


def test_skill_zip_downloads_the_skill_tree(profile_client):
    res = profile_client.get("/ai/skill.zip")
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/zip"
    assert res.headers["content-disposition"] == 'attachment; filename="using-argus-cli.zip"'

    names = zipfile.ZipFile(io.BytesIO(res.content)).namelist()
    assert "using-argus-cli/SKILL.md" in names
    assert "using-argus-cli/references/commands.md" in names
