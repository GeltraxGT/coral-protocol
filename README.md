# Coral Protocol

Reef accretion architecture: a service accretes capacity layer by layer,
symbiont helpers multiply it while conditions are good, **bleaching** sheds
those symbionts under heat stress to protect the core, storms break structure,
and the reef regrows from surviving skeleton.

**Live demo:** https://geltraxgt.github.io/coral-protocol/
**Spec:** [SPEC.md](SPEC.md) (RFC-style, explicitly not IETF)

![Demo](docs/screenshots/demo.png)
![Bleached reef](docs/screenshots/bleached.png)
![Bleaching and regrowth](docs/screenshots/bleach.gif)

Simulation throughout. Numbers measure the mechanism, not real reefs or
real systems.

## Design

- **Coral:** rate-limited accretion (0.06 layers/tick), symbionts add up to
  +60% capacity, bleaching sheds symbionts fast above heat 0.65 (damage is
  proportional to symbionts retained, so shedding protects health), slow
  recolonisation when cool, storm breakage of layers, regrowth boosted by
  surviving skeleton fraction.
- **Monolith:** cheap capacity in 20-unit steps every 12 ticks, whole-block
  heat/storm damage, slow repair.
- **Microservices:** elastic scaling, coordination cost growing with unit
  count squared, heat cascade failures that autoscaling fights at a price.
- Identical seeded demand/stress trace across policies per scenario+seed.

## Benchmark (real run, `bench/results.json`, 5 seeds, means)

Availability / cost per served:

| scenario | coral | monolith | microservices |
|---|---:|---:|---:|
| calm_growth | 0.963 / 0.058 | 0.999 / **0.055** | **1.000** / 0.070 |
| heatwave | 0.829 / 0.062 | 0.936 / **0.059** | **0.988** / 0.092 |
| storm | 0.970 / **0.061** | 0.878 / 0.064 | **1.000** / 0.067 |
| heat_and_storm | 0.766 / **0.062** | 0.796 / 0.071 | **0.981** / 0.091 |
| volatile | 0.800 / **0.061** | 0.920 / 0.068 | **1.000** / 0.072 |

Honest reading: **coral loses availability to microservices everywhere** and
to the monolith in calm growth, heatwave, heat-and-storm and volatile —
accretion is slow and bleaching deliberately surrenders capacity. What
bleaching buys is health: heatwave minimum health 0.72 vs monolith 0.54,
coral back to 1.00 and recovered in all 5 seeds where the monolith never
recovers (0/5; heat-and-storm min health 0.32, also 0/5). Coral beats the
monolith after storms (0.970 vs 0.878, recovery ~11 vs ~53 ticks in the
seed-42 run) and is cheapest under storm/volatile stress. Microservices buy
the best availability at the worst cost in every stressed scenario; the
monolith is cheapest when nothing breaks and brittle when it does.

## Run it

```sh
./bin/coral demo
./bin/coral sim --policy coral --scenario heatwave
./bin/coral bench          # writes bench/results.json
python3 -m unittest discover -s tests -v
```

Exit codes: 0 success, 2 usage/refusal, 1 error. The benchmark refuses to
run (and writes nothing) if the core is absent — no fabricated results.

## Honest limits

Toy tick simulation with chosen constants; scalar heat/health; demand and
stress shapes invented; no real deployment, network, or reef measured.
Symbiont poisoning and fake heat signals (forcing bleaching) are discussed
in the SPEC, not defended. The demo mirrors the rules in miniature; bench
numbers are authoritative.

## Future work

Signed heat signals, symbiont quarantine, accretion placement (where layers
grow), multi-reef larval reseeding, second implementation against SPEC.
