from pipeline.core.discover import candidates, read_sitemap

SITEMAP = """<urlset>
<loc>https://shop.test/page/privacy</loc>
<loc>https://shop.test/product/11/dove-nourishing-body-wash-500ml</loc>
<loc>https://shop.test/product/12/dove-nourishing-body-wash-250ml</loc>
<loc>https://shop.test/product/13/lux-nourishing-body-wash-500ml</loc>
<loc>https://shop.test/product/dove-soap-bar</loc>
</urlset>"""


def test_only_product_pages_are_indexed() -> None:
    assert len(read_sitemap(SITEMAP)) == 4


def test_slug_must_carry_the_brand_the_name_and_the_size() -> None:
    index = read_sitemap(SITEMAP)
    found = candidates(index, brand="Dove", name="Nourishing Body Wash", size="500 ml")
    assert found == ["https://shop.test/product/11/dove-nourishing-body-wash-500ml"]
    assert candidates(index, brand="Dove", name="Nourishing Body Wash", size="1 L") == []
    assert candidates(index, brand="Nivea", name="Nourishing Body Wash", size="500 ml") == []
