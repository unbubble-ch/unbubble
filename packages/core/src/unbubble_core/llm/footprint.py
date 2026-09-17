"""What the model calls plausibly cost in energy and water.

Everything else this project publishes is measured. This is not, and the
module is built so that the difference cannot be lost on the way to the page.

We know our token counts exactly: `llm_call` records them per call. We do not
know the rest. DeepSeek publishes no per-token energy figure, we do not know
which datacentre served a request, nor its power usage effectiveness, its
cooling design, its water source or the carbon intensity of its grid at the
hour we called.

**These constants are single values chosen from a published span that runs
about a factor of ten wide.** An earlier version returned a low and a high and
made the page print both. That was more faithful and less usable: a reader
cannot hold "12 to 850 litres" in their head, and the range invited the page
to editorialise about its own uncertainty instead of stating a figure. So each
constant here is the geometric mean of the published span, which is the middle
of the spread on the scale the spread actually varies on, and the page says in
one sentence that the real value could be several times higher or lower.

Sources for the spans these are drawn from:

* Luccioni, Jernite & Strubell (2024), *Power Hungry Processing: Watts Driving
  the Cost of AI Deployment?* -- per-inference energy measured across task
  types and model sizes, the widest published spread for generative text.
* Jegham et al. (2025) and Epoch AI's 2025 replications -- per-query estimates
  for deployed mid-size chat models, an order of magnitude below the 2024
  laboratory figures as serving efficiency improved.
* Li, Yang, Islam & Ren (2023), *Making AI Less Thirsty* -- on-site and
  off-site water per kWh for US datacentres.
"""

from __future__ import annotations

from dataclasses import dataclass

#: Joules per output token. Geometric mean of a published 0.3-3.0 span. Output
#: tokens dominate inference energy because each one is a forward pass.
JOULES_PER_COMPLETION_TOKEN = 0.95

#: Joules per *uncached* input token, geometric mean of a 0.03-0.3 span. Input
#: is processed in one batched pass and is an order of magnitude cheaper per
#: token than generation.
JOULES_PER_PROMPT_TOKEN = 0.095

#: Cached prompt tokens are excluded from the estimate entirely.
#:
#: A cache hit serves an attention state the provider already computed and
#: stored; it is read back rather than recomputed on the GPU. Counting those
#: tokens at the uncached rate would have charged us for arithmetic nobody
#: performed, and at 72 % of our prompt tokens that is most of the estimate.
#: What the read itself costs in storage and memory bandwidth is real and
#: unpublished, so it is left out rather than guessed at -- which makes this
#: figure a floor for the input side.
COUNT_CACHED_PROMPT_TOKENS = False

#: Litres of water per kWh of datacentre electricity, on-site cooling plus the
#: water the generating plant consumes. Geometric mean of a 1.8-12 span.
LITRES_PER_KWH = 4.65

#: Grams of CO2 per kWh, geometric mean of a 30-700 span whose ends are a grid
#: like Switzerland's and a coal-heavy one. We do not know which applies.
GRAMS_CO2_PER_KWH = 145.0

#: kWh for one hour of video streaming, from the Carbon Trust / DIMPACT
#: white paper on video-on-demand (2021), European average across devices and
#: networks.
KWH_PER_STREAMING_HOUR = 0.077

#: Litres of water behind one kilogram of beef, from the Water Footprint
#: Network's product figures (Mekonnen & Hoekstra).
#:
#: Beef rather than coffee, which this compared against until 2026-09-17. A
#: month of calls came to "0.1 to 6.4 cups", a quantity nobody has a feel for.
#: Against beef the same water is a few grams, which is a portion size a reader
#: can picture. The caveat the page must print is unchanged and applies more
#: strongly here: most of the beef figure is green water, rain that fell on
#: pasture and feed crops, while a datacentre draws from a supply with other
#: uses.
LITRES_PER_KG_BEEF = 15_400.0

_JOULES_PER_KWH = 3_600_000.0


@dataclass(frozen=True)
class FootprintEstimate:
    """One window's estimated footprint, with the tokens it was derived from.

    The tokens travel with the estimate on purpose: they are the only exact
    numbers here, and a reader who distrusts our constants can redo the
    arithmetic with their own.
    """

    #: Prompt tokens the provider actually computed, cache hits removed.
    billed_prompt_tokens: int
    completion_tokens: int
    kwh: float
    litres: float
    grams_co2: float
    #: The same energy and water against a yardstick a reader already has:
    #: hours of video streaming, and grams of beef. Derived here rather than in
    #: the page so the arithmetic exists once.
    streaming_hours: float
    beef_grams: float


def estimate(
    *, prompt_tokens: int, cached_prompt_tokens: int, completion_tokens: int
) -> FootprintEstimate:
    """Estimate the energy, water and carbon behind a window of token counts."""
    billed = prompt_tokens if COUNT_CACHED_PROMPT_TOKENS else prompt_tokens - cached_prompt_tokens
    billed = max(0, billed)
    joules = billed * JOULES_PER_PROMPT_TOKEN + completion_tokens * JOULES_PER_COMPLETION_TOKEN
    kwh = joules / _JOULES_PER_KWH
    litres = kwh * LITRES_PER_KWH
    return FootprintEstimate(
        billed_prompt_tokens=billed,
        completion_tokens=completion_tokens,
        kwh=kwh,
        litres=litres,
        grams_co2=kwh * GRAMS_CO2_PER_KWH,
        streaming_hours=kwh / KWH_PER_STREAMING_HOUR,
        beef_grams=litres / LITRES_PER_KG_BEEF * 1000,
    )
