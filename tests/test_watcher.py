from keyman_sniper.watcher import VideoInfo, fetch_latest_video, parse_rss_xml, parse_videos_html


def test_parse_videos_html_extracts_latest():
    html = (
        '<script>var ytInitialData = {"contents":{"twoColumnBrowseResultsRenderer":'
        '{"tabs":[{"tabRenderer":{"content":{"richGridRenderer":{"contents":'
        '[{"richItemRenderer":{"content":{"videoRenderer":{"videoId":"EBSolu9Q0Xo",'
        '"title":{"runs":[{"text":"Test Video"}]}}}}}]}}}}]}}};</script>'
    )
    videos = parse_videos_html(html)
    assert videos == [VideoInfo("EBSolu9Q0Xo", "Test Video", "https://www.youtube.com/watch?v=EBSolu9Q0Xo")]


def test_parse_rss_xml_fallback():
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">'
        "  <entry><yt:videoId>vid123</yt:videoId><title>New Upload</title></entry>"
        "</feed>"
    )
    assert parse_rss_xml(xml) == [VideoInfo("vid123", "New Upload", "https://www.youtube.com/watch?v=vid123")]


def test_fetch_latest_video_falls_back_to_rss_when_html_broken(monkeypatch):
    rss = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">'
        "  <entry><yt:videoId>rss999</yt:videoId><title>RSS Title</title></entry>"
        "</feed>"
    )

    def fake_get(url: str, timeout: float) -> str:
        if url.endswith("/videos"):
            return "<html>no initial data</html>"
        return rss

    monkeypatch.setattr("keyman_sniper.watcher._http_get_text", fake_get)
    assert fetch_latest_video("@K3ymaN", "UCXjG17d8H0MR-X2OfFZiMDA") == VideoInfo(
        "rss999", "RSS Title", "https://www.youtube.com/watch?v=rss999"
    )


def test_fetch_latest_video_http_error_falls_back_and_dual_failure_returns_none(monkeypatch):
    import httpx

    rss = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">'
        "  <entry><yt:videoId>rss777</yt:videoId><title>Fallback</title></entry>"
        "</feed>"
    )

    def raise_then_rss(url: str, timeout: float) -> str:
        if url.endswith("/videos"):
            raise httpx.HTTPError("timeout")
        return rss

    monkeypatch.setattr("keyman_sniper.watcher._http_get_text", raise_then_rss)
    assert fetch_latest_video("@K3ymaN", "UCXjG17d8H0MR-X2OfFZiMDA") == VideoInfo(
        "rss777", "Fallback", "https://www.youtube.com/watch?v=rss777"
    )

    def raise_both(url: str, timeout: float) -> str:
        raise httpx.HTTPError("down")

    monkeypatch.setattr("keyman_sniper.watcher._http_get_text", raise_both)
    assert fetch_latest_video("@K3ymaN", "UCXjG17d8H0MR-X2OfFZiMDA") is None
