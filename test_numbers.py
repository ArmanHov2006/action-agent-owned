import pytest

from judge import judge, parse_thresholds, to_number


@pytest.mark.parametrize("goal, expected", [
    (" >=200 reviews and >=4.5 stars", {"review_count": 200, "rating": 4.5}),
    ("at least 1,000 reviews and 4 stars", {"review_count": 1000, "rating": 4}),
    ("over 10K customer reviews", {"review_count": 10000}),
    ("1.5k ratings, 4.5 out of 5 stars", {"review_count": 1500, "rating": 4.5}),
    ("200+ reviews and 4+ stars", {"review_count": 200, "rating": 4}),
    ("find me a nice blender", {}),
])
def test_parse_thresholds(goal, expected):
    assert parse_thresholds(goal) == expected


@pytest.mark.parametrize("text, expected", [
    (250, 250), ("1,234", 1234), ("$289.00", 289), ("18.2K", 18200),
    ("18.2K reviews", 18200), ("1.2M", 1200000), ("4.6 out of 5", 4.6),
    ("5 monitors", 5), ("no reviews yet", None),
])
def test_to_number(text, expected):
    assert to_number(text) == expected


def test_limit_with_a_comma_is_enforced():
    # "1,000 reviews" used to be read as 0, so every product cleared the limit.
    run = {"goal": "at least 1,000 reviews and 4 stars",
           "collected": [{"review_count": 12, "rating": 4.9}]}
    assert judge(run)["correct"] is False
