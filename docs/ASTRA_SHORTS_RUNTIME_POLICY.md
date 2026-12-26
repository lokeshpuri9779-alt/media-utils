# ASTRA Shorts runtime policy

New caption-only production candidates use the explicit `publisher_any_duration_v1`
profile: any positive, finite encoded runtime up to and including 180 seconds is
eligible for duration validation. YouTube classifies square or vertical videos
up to three minutes as Shorts on standard channels. There is no universal 50–60
second target. Natural narration and the content's actual pacing determine
runtime; the renderer must not pad, slow, or truncate content merely to hit a
duration target.

Duration validation still checks the 180-second platform ceiling and that the
encoded video, audio, and caption timelines agree, that captions remain
synchronized and readable, and that the media is valid. Passing duration validation does not grant editorial approval,
production readiness, publisher eligibility, or upload authorization.

## Backward compatibility

Previously issued signed artifacts may retain legacy profile metadata. The
legacy `publisher_short_50_60_v1` profile accepts runtimes strictly greater
than 45 seconds and strictly less than 65 seconds; its identifier is historical
and must not be interpreted as a literal 50–60 second rule. The legacy review
profile remains available only for its existing review contract.

Long-form videos retain their separate landscape and 60–3600 second duration
contract. These long-form limits do not apply to caption-only Shorts.
