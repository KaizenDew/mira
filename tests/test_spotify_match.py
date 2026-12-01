"""Sesli istekte bozuk duyulan şarkı adından doğru şarkıyı seçme (2026-12-01 gerçek kayıtlarından)."""

from mira.tools.spotify import _artist_in_query, is_generic_music_request, match_score


def test_misheard_title_prefers_the_real_song():
    # "Bana Rastla - Doğu Marin" istendi, "Rahatla Doğum Marin" duyuldu; Spotify ilk sonuç olarak bunu veriyordu
    real = match_score("bana rahatla doğum Marin", "Bana Rastla", "Doğu Marin")
    wrong = match_score("bana rahatla doğum Marin", "Rahatlatıcı Doğa", "Doğanın Müziği")
    assert real > wrong and real > 0.6


def test_exact_title_beats_longer_lookalike():
    assert match_score("bana rastla", "Bana Rastla", "Doğu Marin") > match_score("bana rastla", "BANA RASTLADILAR", "Efor372")


def test_artist_found_inside_misheard_words():
    assert _artist_in_query("Doğu Marin", "rahatla doğum marin")
    assert not _artist_in_query("Ahmet Kaya", "rahatla doğum marin")


def test_generic_requests_are_not_song_names():
    for q in ("random", "rastgele bir şarkı", "bir şarkı aç", "karışık çal", "Spotify'dan rastgele müzik"):
        assert is_generic_music_request(q), q
    for q in ("Random Furkan Soysal", "bana rastla", "Tarkan Şımarık"):
        assert not is_generic_music_request(q), q


def test_long_heard_sentence_still_finds_the_song():
    from mira.tools.spotify import heard_score

    said = "Şarkıyı döngüye alır mısın? Bana rastlat ve döngüyü al. Sürekli çalsın bittikçe."
    assert heard_score(said, "Bana Rastla", "Doğu Marin") > heard_score(said, "Sana Rastladım Yetmezmis Gibi", "Volkan Erdoğan")
    said = "Doğum yeri bana rastla aç."
    assert heard_score(said, "Bana Rastla", "Doğu Marin") > heard_score(said, "Doğuma Gidiş", "Demir Demirkan")


def test_model_saying_random_does_not_override_a_named_song():
    from mira.tools.spotify import _GENERIC_WORDS, _normalize_text

    assert not _GENERIC_WORDS.search(_normalize_text("Hayır, bana rastla aç."))
    assert _GENERIC_WORDS.search(_normalize_text("Rastgele bir şarkı aç"))


def test_single_track_plays_from_its_album(monkeypatch):
    """Tek şarkı bitince susmasın: albümünden o şarkıyla başlatılır, sonrasını Spotify seçer."""
    import asyncio

    from mira.config import load_settings
    from mira.tools import spotify

    api = spotify.SpotifyAPIClient(load_settings())
    sent = []

    async def fake_request(method, path, params=None, json_body=None):
        sent.append(json_body)
        return (204, {}) if len(sent) == 1 or "uris" in json_body else (400, {})

    async def device():
        return "pc"

    monkeypatch.setattr(api, "_request", fake_request)
    monkeypatch.setattr(api, "_ensure_device", device)
    assert asyncio.run(api.play_entity("spotify:track:t", "track", album="spotify:album:a"))["ok"]
    assert sent == [{"context_uri": "spotify:album:a", "offset": {"uri": "spotify:track:t"}}]
    # albüm yoksa eskisi gibi tek şarkı
    sent.clear()
    asyncio.run(api.play_entity("spotify:track:t", "track"))
    assert sent == [{"uris": ["spotify:track:t"]}]
    # albümle başlatılamazsa tek şarkıya düşer
    async def album_fails(method, path, params=None, json_body=None):
        sent.append(json_body)
        return (204, {}) if "uris" in json_body else (403, {})
    monkeypatch.setattr(api, "_request", album_fails)
    sent.clear()
    assert asyncio.run(api.play_entity("spotify:track:t", "track", album="spotify:album:a"))["ok"]
    assert sent[-1] == {"uris": ["spotify:track:t"]}
