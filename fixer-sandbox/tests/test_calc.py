from src.calc import average, clamp, percentage


def test_average_of_several_numbers():
    assert average([1, 2, 3, 4]) == 2.5


def test_average_of_one_number():
    assert average([7]) == 7


def test_average_of_empty_list_is_zero():
    # An empty list has no mean. This codebase's contract is that it reports 0
    # rather than raising, because callers pass in user-supplied lists.
    assert average([]) == 0


def test_percentage():
    assert percentage(25, 200) == 12.5


def test_clamp_within_range():
    assert clamp(5, 0, 10) == 5


def test_clamp_below_and_above():
    assert clamp(-1, 0, 10) == 0
    assert clamp(99, 0, 10) == 10
