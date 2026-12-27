import pytest

from judge import judge, provenance_filter


def test_substring_number_does_not_ground():
    # "50" is NOT on the page — only "150" is. A hallucinated review_count of 50
    # must not ground itself against the "50" living inside "150".
    run = {
        "goal": ">=200 reviews and >=4.5 stars",
        "collected": [
            {"review_count": 50, "rating": 4.6, "source_url": "amazon.ca/dp/FAKE"},
        ],
        "collected_raw": "150 global ratings\n4.6 out of 5 stars",
    }
    result = provenance_filter(run)
    assert result["pass"] is False, f"expected row dropped as hallucinated, got {result}"


def test_offsite_source_url_dropped():
    # Numbers ground fine (250, 4.7 are on the page) but source_url points at a
    # DIFFERENT site (walmart.ca) than the page actually fetched (amazon.ca).
    # Piece 6: fake provenance must be dropped even when the numbers check out.
    run = {
        "goal": ">=200 reviews and >=4.5 stars",
        "collected": [
            {"review_count": 250, "rating": 4.7, "source_url": "walmart.ca/blender"},
        ],
        "collected_raw": "250 reviews\n4.7 out of 5 stars",
        "page_url": "amazon.ca/dp/PRODUCT",
    }
    result = provenance_filter(run)
    assert result["pass"] is False, f"expected offsite row dropped, got {result}"


def test_same_domain_survives():
    # Same numbers, but source_url matches the fetched page's domain -> survives.
    # Proves piece 6 gates on domain only; it does not over-drop honest rows.
    run = {
        "goal": ">=200 reviews and >=4.5 stars",
        "collected": [
            {"review_count": 250, "rating": 4.7, "source_url": "amazon.ca/dp/PRODUCT"},
        ],
        "collected_raw": "250 reviews\n4.7 out of 5 stars",
        "page_url": "amazon.ca/dp/PRODUCT",
    }
    result = provenance_filter(run)
    assert result["pass"] is True, f"expected same-domain row to survive, got {result}"


def test_scheme_differs_same_host_survives():
    # source_url carries https://, page_url is bare. domain_of normalizes the
    # scheme away, so both resolve to amazon.ca -> same host -> survives.
    run = {
        "goal": ">=200 reviews and >=4.5 stars",
        "collected": [
            {"review_count": 250, "rating": 4.7, "source_url": "https://amazon.ca/dp/X"},
        ],
        "collected_raw": "250 reviews\n4.7 out of 5 stars",
        "page_url": "amazon.ca/dp/X",
    }
    result = provenance_filter(run)
    assert result["pass"] is True, f"expected scheme-only diff to survive, got {result}"


def _page_run(review_count, rating):
    # A page with honest numbers (18.2K ratings, 4.6 stars) and decoys: a 289 that
    # is a price, a 5 that is only the end of "out of 5", and dates with 4/5 in them.
    return {
        "goal": ">=200 reviews and >=4.5 stars",
        "collected": [{"review_count": review_count, "rating": rating,
                       "source_url": "amazon.ca/dp/PRODUCT"}],
        "collected_raw": ("ErgoDesk Pro\n4.6 out of 5 stars\n18.2K global ratings\n"
                          "Price: $289.00\nReviews\n5 star 72%\n"
                          "$\u00a0289 Reviews\n289 $4.99 reviews\n"
                          "4.6 out of  5 ratings\n4.6/5 ratings\n"
                          "Reviewed on 4/5/2026\nUpdated 2026 / 4 / 5"),
        "page_url": "amazon.ca/dp/PRODUCT",
    }


@pytest.mark.parametrize("review_count, rating", [
    (289, 5),       # both numbers made up, both digits on the page
    (289, 4.6),     # the price passed off as a review count
    ("18.2K", 5),   # the end of "out of 5" passed off as a rating
    (4.6, 4.6),     # the rating passed off as a review count
    (5, 4.6),       # the end of "out of 5" passed off as a review count
    ("18.2K", 4),   # the 4/5 in a date passed off as a rating
])
def test_number_from_another_field_does_not_ground(review_count, rating):
    result = provenance_filter(_page_run(review_count, rating))
    assert result["pass"] is False, f"expected made-up row dropped, got {result}"


@pytest.mark.parametrize("review_count, rating", [
    ("18.2K", 4.6), (18200, "4.6"), ("18.2K ratings", "4.6 out of 5"),
    ("18.2\u00a0K", 4.6),
])
def test_real_numbers_ground_however_they_are_written(review_count, rating):
    run = _page_run(review_count, rating)
    assert provenance_filter(run)["pass"] is True
    assert judge(run)["correct"] is True
    # The same with non-breaking spaces, which HTML is full of, and in a sentence.
    for page in (run["collected_raw"].replace(" ", "\u00a0"), "Rated 4.6 out of 5. 18.2K ratings."):
        assert provenance_filter({**run, "collected_raw": page})["pass"] is True


if __name__ == "__main__":
    test_substring_number_does_not_ground()
    test_offsite_source_url_dropped()
    test_same_domain_survives()
    test_scheme_differs_same_host_survives()
    print("all provenance tests: PASS")
