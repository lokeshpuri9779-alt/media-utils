# ASTRA Shorts runtime policy

Every new LOKI caption-only Short must have a positive encoded runtime that is
strictly shorter than 60 seconds. There is no minimum duration. Exactly
60.000 seconds is invalid; any duration at or above 60 seconds is rejected.

New LOKI THE GAME CHANGER candidates use the explicit
`loki_short_max_60_v1` profile. Natural narration and the idea determine the
runtime. The generator must never pad, repeat, slow, or truncate narration merely
to reach a duration target.

The backward-compatible `publisher_any_duration_v1` profile retains its
existing strict under-60-second rule. The LOKI profile has the same strict
ceiling and no minimum. The legacy `publisher_short_50_60_v1` profile remains
available only for verifying previously issued signed artifacts; it must not
be used to authorize a new Short that is 60 seconds or longer.

Duration validation checks the measured encoded media runtime. Caption, audio,
and video timelines must agree; captions must remain synchronized and readable.
Passing duration validation does not grant editorial approval, production
readiness, publisher eligibility, or upload authorization.

## Backward compatibility

Previously issued signed artifacts may retain legacy profile metadata. The
legacy review profile remains available only for its existing review contract.
Long-form videos retain their separate landscape and 60–3600 second duration
contract. These long-form limits do not apply to Shorts.
