from app.feeds import category_for, clean_url, parse_feed


def test_url_normalization():
    assert clean_url('https://example.com/test/?utm_source=x&keep=1#part') == 'https://example.com/test?keep=1'
    assert clean_url('javascript:alert(1)') == ''


def test_dubs():
    assert category_for('New Hindi Dub Announced', '', 'Crunchyroll') == 'hindi_dub'
    assert category_for('English Dub cast', '', 'Crunchyroll') == 'english_dub'
    assert category_for('New anime', '', 'r/anime') == 'community'


def test_parse_feed():
    xml = '<rss version="2.0"><channel><item><title>Anime trailer</title><link>https://example.com/news</link><description>&lt;p&gt;Official trailer&lt;/p&gt;</description></item></channel></rss>'
    result = parse_feed(xml, 'Publisher', 5)
    assert len(result) == 1
    assert result[0].category == 'trailer'
    assert result[0].summary == 'Official trailer'
