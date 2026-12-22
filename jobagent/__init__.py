"""Job Agent: a generic, profile-driven job search pipeline.

Python does the steady, repeatable work (collect, dedupe, sort into baskets,
schedule warm-ups, write the Excel tracker and the daily message).
Claude agents do the thinking work (scoring, tailoring, people research) and
drop their results as JSON files into the profile's inbox.
"""

__version__ = "0.1.0"
