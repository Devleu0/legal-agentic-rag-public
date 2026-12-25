from legal_agentic_rag.rate_limit import RateLimiter


def test_each_client_gets_its_own_window():
    limiter = RateLimiter(2)
    assert [limiter.allow("a", now=0), limiter.allow("a", now=1), limiter.allow("a", now=2)] == [True, True, False]
    assert limiter.allow("b", now=2)
    # A minute after the first request, one slot opens again.
    assert limiter.allow("a", now=60.5)
    assert not limiter.allow("a", now=60.6)


def test_zero_turns_the_limit_off():
    limiter = RateLimiter(0)
    assert all(limiter.allow("a", now=0) for _ in range(1000))
