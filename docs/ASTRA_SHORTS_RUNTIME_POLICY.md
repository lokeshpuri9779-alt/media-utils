# ASTRA Shorts runtime policy

New LOKI THE GAME CHANGER caption-only production candidates use the explicit
`loki_short_max_60_v1` profile: there is no minimum runtime; encoded runtime
must be positive and may be exactly 60 seconds, but must not exceed 60 seconds.
The idea determines narration length. The generator must never pad, repeat, slow,
or truncate narration merely to hit a duration target.

The backward-compatible `publisher_any_duration_v1` profile remains available
for previously created candidates and accepts any positive runtime strictly below
60 seconds; new LOKI production runs use the inclusive 60-second ceiling profile.

Duration validation still checks that the encoded video, audio, and caption
timelines agree, that captions remain synchronized and readable, and that the
media is valid. Passing duration validation does not grant editorial approval,
production readiness, publisher eligibility, or upload authorization.

## Backward compatibility

Previously issued signed artifacts may retain legacy profile metadata. The
legacy `publisher_short_50_60_v1` profile accepts runtimes strictly greater
than 45 seconds and strictly less than 65 seconds; its identifier is historical
and must not be interpreted as a literal 50–60 second rule. The legacy review
profile remains available only for its existing review contract.

Long-form videos retain their separate landscape and 60–3600 second duration
contract. These long-form limits do not apply to caption-only Shorts.
