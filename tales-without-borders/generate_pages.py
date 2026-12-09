#!/usr/bin/env python3
"""Generate one SEO page per Tales Without Borders video.

Reads the curated Phase 1 video list below (strongest videos first:
the 2 relaxation videos + the 10 most-viewed stories, all titles/links/
descriptions verified against the tracker and the live YouTube pages).

Usage:
    python3 generate_pages.py            # Phase 1 only (default)
    python3 generate_pages.py --all      # Phase 1 + every video found in the
                                         # tracker + any day5-nature video that
                                         # already has a YouTube URL
    python3 generate_pages.py --dry-run  # print what would be built

Idempotent: re-running only adds missing pages and regenerates
sitemap.xml + the video list on index.html; it never duplicates pages
and never deletes anything. Run from anywhere; paths resolve from
this script's directory (the site root).
"""
import argparse
import html
import json
import os
import re
import sys
from datetime import date

SITE_DIR = os.path.dirname(os.path.abspath(__file__))
SITE_URL = "https://sayedwahed.github.io/home-shopping/tales-without-borders"
CHANNEL_URL = "https://www.youtube.com/@TalesWithoutBordertv"
STORE_URL = "https://home-shopping-opal.vercel.app/"
TRACKER = os.path.expanduser("~/workspace/tales-10day-challenge.md")
NATURE_BASE = os.path.expanduser(
    "~/workspace/goals/tales-without-borders-youtube-channel/hidden_files"
)

# ---------------------------------------------------------------------------
# Curated Phase 1 videos. Every field was verified against the tracker
# (~/workspace/tales-10day-challenge.md, ~/memory/2026-11-28.md) and the
# live YouTube description of each video. Arabic text is either the video's
# own Arabic description or a translation of the same verified facts.
# ---------------------------------------------------------------------------
VIDEOS = [
    {
        "slug": "gentle-night-rain",
        "kind": "relaxation",
        "title": "3 Hours of Gentle Night Rain | Rain Sounds for Sleeping \u2013 Dark Screen to Beat Insomnia \u2013 No Ads",
        "url": "https://youtu.be/8WsnrSiOyfQ",
        "date": "2026-12-01",
        "duration": "PT3H",
        "desc_en": (
            "Fall asleep fast to the gentle sound of night rain on a dark screen. "
            "The steady rhythm of the rain masks background noise and helps you drift into deep, "
            "restful sleep.\n\n"
            "Perfect for: sleeping, relaxation, studying, reading, meditation.\n\n"
            "No music, no voice, no ads \u2014 just pure rain sounds.\n\n"
            "More relaxing sounds on this channel: Crackling Fireplace (1 hour): "
            "https://youtu.be/25vuf9LWZY0"
        ),
        "desc_ar": (
            "\u0623\u0635\u0648\u0627\u062a \u0645\u0637\u0631 \u0647\u0627\u062f\u0626 \u0644\u0645\u062f\u0629 3 \u0633\u0627\u0639\u0627\u062a "
            "\u0644\u0645\u0633\u0627\u0639\u062f\u062a\u0643 \u0639\u0644\u0649 \u0627\u0644\u0646\u0648\u0645 \u0627\u0644\u0639\u0645\u064a\u0642 "
            "\u2014 \u0628\u062f\u0648\u0646 \u0645\u0648\u0633\u064a\u0642\u0649\u060c \u0628\u062f\u0648\u0646 \u0635\u0648\u062a\u060c "
            "\u0628\u062f\u0648\u0646 \u0625\u0639\u0644\u0627\u0646\u0627\u062a\u060c \u0648\u0634\u0627\u0634\u0629 \u062f\u0627\u0643\u0646\u0629. "
            "\u0645\u062b\u0627\u0644\u064a \u0644\u0644\u0646\u0648\u0645\u060c \u0648\u0627\u0644\u0627\u0633\u062a\u0631\u062e\u0627\u0621\u060c "
            "\u0648\u0627\u0644\u062f\u0631\u0627\u0633\u0629\u060c \u0648\u0627\u0644\u062a\u0623\u0645\u0644. \u0636\u0639 \u0647\u0627\u062a\u0641\u0643 "
            "\u062c\u0627\u0646\u0628\u064b\u0627\u060c \u0648\u0623\u063a\u0645\u0636 \u0639\u064a\u0646\u064a\u0643\u060c "
            "\u0648\u062f\u0639 \u0635\u0648\u062a \u0627\u0644\u0645\u0637\u0631 \u064a\u0647\u062f\u0651\u0626\u0643 \u062d\u062a\u0649 \u062a\u0646\u0627\u0645. "
            "\U0001f327\ufe0f\U0001f634"
        ),
    },
    {
        "slug": "crackling-fireplace",
        "kind": "relaxation",
        "title": "1 Hour of Crackling Fireplace Sounds for Sleeping | Cozy Fire Sounds to Fall Asleep \u2013 No Ads",
        "url": "https://youtu.be/25vuf9LWZY0",
        "date": "2026-12-01",
        "duration": "PT1H",
        "desc_en": (
            "Fall asleep to the warm crackling of a real fireplace. The soft pops and crackles of "
            "burning logs create a cozy atmosphere perfect for deep sleep and relaxation.\n\n"
            "Perfect for: sleeping, relaxation, studying, reading, meditation, cozy winter evenings.\n\n"
            "No music, no voice, no ads \u2014 just pure fire sounds.\n\n"
            "More relaxing sounds on this channel: Gentle Night Rain (3 hours): "
            "https://youtu.be/8WsnrSiOyfQ"
        ),
        "desc_ar": (
            "\u0623\u0635\u0648\u0627\u062a \u0645\u0648\u0642\u062f \u0645\u0634\u062a\u0639\u0644 \u0644\u0645\u062f\u0629 \u0633\u0627\u0639\u0629 "
            "\u0643\u0627\u0645\u0644\u0629 \u0644\u0645\u0633\u0627\u0639\u062f\u062a\u0643 \u0639\u0644\u0649 \u0627\u0644\u0646\u0648\u0645 \u0627\u0644\u0639\u0645\u064a\u0642 "
            "\u2014 \u0628\u062f\u0648\u0646 \u0645\u0648\u0633\u064a\u0642\u0649\u060c \u0628\u062f\u0648\u0646 \u0635\u0648\u062a\u060c \u0628\u062f\u0648\u0646 "
            "\u0625\u0639\u0644\u0627\u0646\u0627\u062a. \u0646\u0627\u0631 \u062d\u0642\u064a\u0642\u064a\u0629 \u0645\u0634\u062a\u0639\u0644\u0629 "
            "\u0648\u062d\u0637\u0628 \u064a\u0637\u0642\u0637\u0642 \u0648\u062c\u0645\u0631 \u0645\u062a\u0648\u0647\u062c. \u0645\u062b\u0627\u0644\u064a "
            "\u0644\u0644\u0646\u0648\u0645\u060c \u0648\u0627\u0644\u0627\u0633\u062a\u0631\u062e\u0627\u0621\u060c \u0648\u0627\u0644\u062f\u0631\u0627\u0633\u0629\u060c "
            "\u0648\u0627\u0644\u062a\u0623\u0645\u0644. \u0636\u0639 \u0647\u0627\u062a\u0641\u0643 \u062c\u0627\u0646\u0628\u064b\u0627\u060c \u0648\u0623\u063a\u0645\u0636 "
            "\u0639\u064a\u0646\u064a\u0643\u060c \u0648\u062f\u0639 \u0635\u0648\u062a \u0627\u0644\u0646\u0627\u0631 \u064a\u0647\u062f\u0651\u0626\u0643 \u062d\u062a\u0649 "
            "\u062a\u0646\u0627\u0645. \U0001f525\U0001f634"
        ),
    },
    {
        "slug": "elephant-broke-her-tusk",
        "kind": "story",
        "title": "Why This Elephant Broke Her Own Tusk to Save Her Calf \U0001f418",
        "url": "https://youtube.com/shorts/p5DzSEcbZk0",
        "date": "2026-11-28",
        "desc_en": (
            "Why would an elephant break her own tusk? \U0001f418 A mother elephant faced an impossible "
            "choice: leave her calf trapped... or break free. When her calf got wedged between two trees, "
            "the mother pulled with all her strength and snapped her own tusk to free her baby. "
            "Elephants feel love, grief and loyalty \u2014 just like us."
        ),
        "desc_ar": (
            "\u0644\u0645\u0627\u0630\u0627 \u062a\u0643\u0633\u0631 \u0641\u064a\u0644\u0629 \u0646\u0627\u0628\u0647\u0627 \u0628\u0646\u0641\u0633\u0647\u0627\u061f "
            "\U0001f418 \u0648\u0627\u062c\u0647\u062a \u0623\u0645 \u0641\u064a\u0644\u0629 \u062e\u064a\u0627\u0631\u064b\u0627 \u0645\u0633\u062a\u062d\u064a\u0644\u064b\u0627: "
            "\u0623\u0646 \u062a\u062a\u0631\u0643 \u0635\u063a\u064a\u0631\u0647\u0627 \u0645\u062d\u0627\u0635\u0631\u064b\u0627... \u0623\u0648 \u062a\u062a\u062d\u0631\u0631. "
            "\u0639\u0646\u062f\u0645\u0627 \u0639\u0644\u0642 \u0635\u063a\u064a\u0631\u0647\u0627 \u0628\u064a\u0646 \u0634\u062c\u0631\u062a\u064a\u0646\u060c "
            "\u0633\u062d\u0628\u062a \u0627\u0644\u0623\u0645 \u0628\u0643\u0644 \u0642\u0648\u062a\u0647\u0627 \u0648\u0643\u0633\u0631\u062a \u0646\u0627\u0628\u0647\u0627 "
            "\u0644\u062a\u062d\u0631\u0631 \u0635\u063a\u064a\u0631\u0647\u0627. \u0627\u0644\u0641\u064a\u0644\u0629 \u062a\u0634\u0639\u0631 \u0628\u0627\u0644\u062d\u0628 "
            "\u0648\u0627\u0644\u062d\u0632\u0646 \u0648\u0627\u0644\u0648\u0641\u0627\u0621 \u2014 \u0645\u062b\u0644\u0646\u0627 \u062a\u0645\u0627\u0645\u064b\u0627."
        ),
    },
    {
        "slug": "shirley-and-jenny",
        "kind": "story",
        "title": "They Bent Steel Bars to Reach Each Other \u2014 After 22 Years Apart \U0001f418",
        "url": "https://www.youtube.com/shorts/HsjhC8x4gIs",
        "date": "2026-11-29",
        "desc_en": (
            "They bent steel bars to reach each other \u2014 after 22 years apart. \U0001f418 In 1999, an "
            "elephant named Shirley arrived at The Elephant Sanctuary in Tennessee. She had spent 22 years "
            "alone in a zoo. But Jenny, who already lived there, went wild with excitement the moment she "
            "saw her. Keepers checked the records \u2014 and found the truth. Twenty-two years earlier, "
            "Shirley and Jenny had performed in the same circus, when Jenny was just a baby. They had been "
            "separated for 22 years. And Jenny remembered. All night, the two elephants pushed against the "
            "steel bars between them so hard that the bars bent. In the morning, keepers opened the gate. "
            "For the next seven years, Shirley and Jenny were inseparable \u2014 like mother and daughter."
        ),
        "desc_ar": (
            "\u0642\u0635\u0629 \u062d\u0642\u064a\u0642\u064a\u0629 \u0645\u0624\u062b\u0631\u0629: \u0641\u064a \u0639\u0627\u0645 1999\u060c "
            "\u0648\u0635\u0644\u062a \u0627\u0644\u0641\u064a\u0644\u0629 \u0634\u064a\u0631\u0644\u064a \u0625\u0644\u0649 \u0645\u062d\u0645\u064a\u0629 "
            "\u0627\u0644\u0641\u064a\u0644\u0629 \u0641\u064a \u062a\u064a\u0646\u064a\u0633\u064a \u0628\u0639\u062f 22 \u0639\u0627\u0645\u064b\u0627 \u0648\u062d\u064a\u062f\u0629 "
            "\u0641\u064a \u062d\u062f\u064a\u0642\u0629 \u062d\u064a\u0648\u0627\u0646\u060c \u0641\u0627\u0633\u062a\u0642\u0628\u0644\u062a\u0647\u0627 \u0627\u0644\u0641\u064a\u0644\u0629 "
            "\u062c\u064a\u0646\u064a \u0628\u062d\u0645\u0627\u0633 \u0634\u062f\u064a\u062f \u2014 \u0641\u0642\u062f \u0643\u0627\u0646\u062a\u0627 \u062a\u0624\u062f\u064a\u0627\u0646 "
            "\u0645\u0639\u064b\u0627 \u0641\u064a \u0627\u0644\u0633\u064a\u0631\u0643 \u0646\u0641\u0633\u0647 \u0642\u0628\u0644 22 \u0639\u0627\u0645\u064b\u0627\u060c "
            "\u0648\u062a\u0630\u0643\u0651\u0631\u062a\u0647\u0627 \u062c\u064a\u0646\u064a \u0641\u0648\u0631\u064b\u0627. \u0642\u0636\u062a\u0627 \u0627\u0644\u0633\u0646\u0648\u0627\u062a "
            "\u0627\u0644\u0633\u0628\u0639 \u0627\u0644\u062a\u0627\u0644\u064a\u0629 \u0645\u0639\u064b\u0627 \u0644\u0627 \u062a\u0641\u062a\u0631\u0642\u0627\u0646."
        ),
    },
    {
        "slug": "motola",
        "kind": "story",
        "title": "A Landmine Took Her Foot \u2014 10 Years Later, She Walked Again \U0001f418",
        "url": "https://www.youtube.com/shorts/W2Oe3n0R0t4",
        "date": "2026-11-29",
        "desc_en": (
            "A landmine took her foot \u2014 but 10 years later, she walked again. \U0001f418 Motola was 38 "
            "when she stepped on a landmine in Thailand in 1999. She walked 10 kilometres on three legs, "
            "over three days, just to reach help. Thirty doctors worked for three and a half hours to save "
            "her life. Then, in 2009, she got a prosthetic leg \u2014 one of the first ever made for an elephant."
        ),
        "desc_ar": (
            "\u0642\u0635\u0629 \u062d\u0642\u064a\u0642\u064a\u0629 \u0645\u0624\u062b\u0631\u0629: \u0627\u0644\u0641\u064a\u0644\u0629 \u0645\u0648\u062a\u0648\u0644\u0627 "
            "\u062f\u0627\u0633\u062a \u0639\u0644\u0649 \u0644\u063a\u0645 \u0623\u0631\u0636\u064a \u0641\u064a \u062a\u0627\u064a\u0644\u0627\u0646\u062f \u0639\u0627\u0645 1999 "
            "\u0641\u0641\u0642\u062f\u062a \u0642\u062f\u0645\u0647\u0627\u060c \u0648\u0633\u0627\u0631\u062a 10 \u0643\u064a\u0644\u0648\u0645\u062a\u0631\u0627\u062a \u0639\u0644\u0649 "
            "\u062b\u0644\u0627\u062b \u0623\u0631\u062c\u0644 \u062e\u0644\u0627\u0644 3 \u0623\u064a\u0627\u0645 \u0644\u062a\u0635\u0644 \u0625\u0644\u0649 \u0627\u0644\u0645\u0633\u062a\u0634\u0641\u0649. "
            "\u0648\u0628\u0639\u062f 10 \u0633\u0646\u0648\u0627\u062a\u060c \u0633\u0627\u0631\u062a \u0645\u062c\u062f\u062f\u064b\u0627 \u0639\u0644\u0649 \u0633\u0627\u0642 "
            "\u0635\u0646\u0627\u0639\u064a\u0629 \u2014 \u0645\u0646 \u0623\u0648\u0627\u0626\u0644 \u0627\u0644\u0623\u0641\u064a\u0627\u0644 \u0641\u064a \u0627\u0644\u0639\u0627\u0644\u0645 "
            "\u0627\u0644\u062a\u064a \u062a\u062d\u0635\u0644 \u0639\u0644\u0649 \u0637\u0631\u0641 \u0635\u0646\u0627\u0639\u064a."
        ),
    },
    {
        "slug": "jadav-payeng-forest",
        "kind": "story",
        "title": "He Planted One Tree Every Day for 40 Years",
        "url": "https://youtube.com/shorts/SiiUvDAUSoc",
        "date": "2026-11-27",
        "desc_en": (
            "In 1979, a boy in India planted one tree. Then another. Every day, for 40 years. Today, his "
            "forest is bigger than Central Park \u2014 home to elephants, tigers, and birds. "
            "Never underestimate a small beginning."
        ),
        "desc_ar": (
            "\u0641\u064a \u0639\u0627\u0645 1979\u060c \u0632\u0631\u0639 \u0635\u0628\u064a \u0641\u064a \u0627\u0644\u0647\u0646\u062f \u0634\u062c\u0631\u0629 "
            "\u0648\u0627\u062d\u062f\u0629. \u062b\u0645 \u0623\u062e\u0631\u0649. \u0643\u0644 \u064a\u0648\u0645\u060c \u0644\u0645\u062f\u0629 40 \u0639\u0627\u0645\u064b\u0627. "
            "\u0627\u0644\u064a\u0648\u0645\u060c \u063a\u0627\u0628\u062a\u0647 \u0623\u0643\u0628\u0631 \u0645\u0646 \u0633\u0646\u062a\u0631\u0627\u0644 \u0628\u0627\u0631\u0643 "
            "\u2014 \u0645\u0648\u0637\u0646 \u0644\u0644\u0641\u064a\u0644\u0629 \u0648\u0627\u0644\u0646\u0645\u0648\u0631 \u0648\u0627\u0644\u0637\u064a\u0648\u0631. "
            "\u0644\u0627 \u062a\u0633\u062a\u0647\u0646 \u0623\u0628\u062f\u064b\u0627 \u0628\u0628\u062f\u0627\u064a\u0629 \u0635\u063a\u064a\u0631\u0629."
        ),
    },
    {
        "slug": "irena-sendler",
        "kind": "story",
        "title": "She Saved 2,500 Children \u2014 Hidden in Suitcases and Toolboxes",
        "url": "https://youtube.com/shorts/FwlIx5pWTC0",
        "date": "2026-11-27",
        "desc_en": (
            "In 1942, in Poland, a young woman named Irena Sendler saw children trapped in the Warsaw "
            "Ghetto. She smuggled them out \u2014 hidden in suitcases, toolboxes, and sacks. One by one, "
            "she saved 2,500 children. Then she buried their real names in glass jars under a tree, so "
            "one day they could find their families again. One woman. 2,500 lives. Courage has no borders."
        ),
        "desc_ar": (
            "\u0641\u064a \u0639\u0627\u0645 1942\u060c \u0641\u064a \u0628\u0648\u0644\u0646\u062f\u0627\u060c \u0631\u0623\u062a \u0634\u0627\u0628\u0629 "
            "\u062a\u062f\u0639\u0649 \u0625\u064a\u0631\u064a\u0646\u0627 \u0633\u064a\u0646\u062f\u0644\u0631 \u0623\u0637\u0641\u0627\u0644\u064b\u0627 \u0645\u062d\u0627\u0635\u0631\u064a\u0646 "
            "\u0641\u064a \u062d\u064a \u0648\u0627\u0631\u0633\u0648 \u0627\u0644\u064a\u0647\u0648\u062f\u064a. \u0647\u0631\u0651\u0628\u062a\u0647\u0645 \u0645\u062e\u0628\u0651\u0626\u064a\u0646 "
            "\u0641\u064a \u062d\u0642\u0627\u0626\u0628 \u0648\u0635\u0646\u0627\u062f\u064a\u0642 \u0623\u062f\u0648\u0627\u062a \u0648\u0623\u0643\u064a\u0627\u0633. "
            "\u0648\u0627\u062d\u062f\u064b\u0627 \u062a\u0644\u0648 \u0627\u0644\u0622\u062e\u0631\u060c \u0623\u0646\u0642\u0630\u062a 2500 \u0637\u0641\u0644. "
            "\u062b\u0645 \u062f\u0641\u0646\u062a \u0623\u0633\u0645\u0627\u0621\u0647\u0645 \u0627\u0644\u062d\u0642\u064a\u0642\u064a\u0629 \u0641\u064a \u0628\u0631\u0637\u0645\u0627\u0646\u0627\u062a "
            "\u0632\u062c\u0627\u062c\u064a\u0629 \u062a\u062d\u062a \u0634\u062c\u0631\u0629\u060c \u0644\u064a\u062a\u0645\u0643\u0646\u0648\u0627 \u064a\u0648\u0645\u064b\u0627 \u0645\u0627 "
            "\u0645\u0646 \u0627\u0644\u0639\u062b\u0648\u0631 \u0639\u0644\u0649 \u0639\u0627\u0626\u0644\u0627\u062a\u0647\u0645. \u0627\u0645\u0631\u0623\u0629 \u0648\u0627\u062d\u062f\u0629. "
            "2500 \u062d\u064a\u0627\u0629. \u0627\u0644\u0634\u062c\u0627\u0639\u0629 \u0644\u0627 \u062a\u0639\u0631\u0641 \u062d\u062f\u0648\u062f\u064b\u0627."
        ),
    },
    {
        "slug": "ning-nong-tsunami",
        "kind": "story",
        "title": "An Elephant Sensed the Tsunami First \u2014 And Saved an 8-Year-Old Girl \U0001f30a",
        "url": "https://www.youtube.com/shorts/VJerjdwdAbY",
        "date": "2026-11-29",
        "desc_en": (
            "An elephant sensed the tsunami before anyone \u2014 and saved an 8-year-old girl. \U0001f30a\U0001f418 "
            "On December 26th, 2004, Amber Owen was riding a baby elephant named Ning Nong on a beach in "
            "Phuket, Thailand. When the sea suddenly pulled back, Ning Nong turned away from the water and "
            "ran inland \u2014 with Amber still on his back. Moments later, a giant wave crashed onto the "
            "beach where they had just been standing. Ning Nong was only four years old. He carried Amber "
            "to higher ground and did not stop until they were safe."
        ),
        "desc_ar": (
            "\u0642\u0635\u0629 \u062d\u0642\u064a\u0642\u064a\u0629 \u0645\u0630\u0647\u0644\u0629: \u0641\u064a 26 \u062f\u064a\u0633\u0645\u0628\u0631 2004\u060c "
            "\u0643\u0627\u0646\u062a \u0627\u0644\u0637\u0641\u0644\u0629 \u0622\u0645\u0628\u0631 \u0623\u0648\u064a\u0646 (8 \u0633\u0646\u0648\u0627\u062a) \u062a\u0631\u0643\u0628 "
            "\u0627\u0644\u0641\u064a\u0644 \u0627\u0644\u0635\u063a\u064a\u0631 \u0646\u064a\u0646\u063a \u0646\u0648\u0646\u063a \u0639\u0644\u0649 \u0634\u0627\u0637\u0626 "
            "\u0628\u0648\u0643\u064a\u062a \u0641\u064a \u062a\u0627\u064a\u0644\u0627\u0646\u062f\u060c \u0641\u0634\u0639\u0631 \u0627\u0644\u0641\u064a\u0644 \u0628\u0627\u0644\u062e\u0637\u0631 "
            "\u0642\u0628\u0644 \u0627\u0644\u062c\u0645\u064a\u0639 \u0648\u0631\u0643\u0636 \u0628\u0647\u0627 \u0625\u0644\u0649 \u0623\u0631\u0636 \u0645\u0631\u062a\u0641\u0639\u0629 "
            "\u0642\u0628\u0644 \u0623\u0646 \u062a\u0636\u0631\u0628 \u0645\u0648\u062c\u0629 \u0627\u0644\u062a\u0633\u0648\u0646\u0627\u0645\u064a \u0627\u0644\u0634\u0627\u0637\u0626. "
            "\u0623\u0646\u0642\u0630 \u062d\u064a\u0627\u062a\u0647\u0627\u060c \u0648\u0623\u0644\u0647\u0645\u062a \u0642\u0635\u062a\u0647\u0645\u0627 \u0631\u0648\u0627\u064a\u0629 "
            "\"Running Wild\" \u0644\u0644\u0643\u0627\u062a\u0628 \u0645\u0627\u064a\u0643\u0644 \u0645\u0648\u0631\u0628\u0648\u0631\u063a\u0648."
        ),
    },
    {
        "slug": "charley-parkhurst",
        "kind": "story",
        "title": "She Drove Stagecoaches for 40 Years \u2014 No One Knew Her Secret \U0001f920",
        "url": "https://youtube.com/shorts/5q9OKH1b210",
        "date": "2026-11-28",
        "desc_en": (
            "She drove stagecoaches through blizzards and bandits for 40 years \u2014 and no one knew her "
            "secret. \U0001f920 Charley Parkhurst was the toughest driver in the Wild West... until the day "
            "she died, when the doctor discovered the truth. Born Charlotte, she disguised herself as a "
            "man to survive in a world that gave women no chance. She voted in an election 20 years before "
            "women were allowed to \u2014 and kept her secret for forty years."
        ),
        "desc_ar": (
            "\u0642\u0627\u062f\u062a \u0639\u0631\u0628\u0627\u062a \u0627\u0644\u0628\u0631\u064a\u062f \u0648\u0633\u0637 \u0627\u0644\u0639\u0648\u0627\u0635\u0641 "
            "\u0627\u0644\u062b\u0644\u062c\u064a\u0629 \u0648\u0642\u0637\u0651\u0627\u0639 \u0627\u0644\u0637\u0631\u0642 \u0644\u0645\u062f\u0629 40 \u0639\u0627\u0645\u064b\u0627 "
            "\u2014 \u0648\u0644\u0645 \u064a\u0639\u0631\u0641 \u0623\u062d\u062f \u0633\u0631\u0651\u0647\u0627. \U0001f920 \u0643\u0627\u0646\u062a \u062a\u0634\u0627\u0631\u0644\u064a "
            "\u0628\u0627\u0631\u0643\u0647\u0631\u0633\u062a \u0623\u0635\u0639\u0628 \u0633\u0627\u0626\u0642 \u0641\u064a \u0627\u0644\u063a\u0631\u0628 \u0627\u0644\u0623\u0645\u0631\u064a\u0643\u064a..."
            " \u062d\u062a\u0649 \u064a\u0648\u0645 \u0648\u0641\u0627\u062a\u0647\u0627\u060c \u0639\u0646\u062f\u0645\u0627 \u0627\u0643\u062a\u0634\u0641 \u0627\u0644\u0637\u0628\u064a\u0628 "
            "\u0627\u0644\u062d\u0642\u064a\u0642\u0629. \u0648\u064f\u0644\u062f\u062a \u0634\u0627\u0631\u0644\u0648\u062a\u060c \u0648\u062a\u0646\u0643\u0651\u0631\u062a "
            "\u0641\u064a \u0647\u064a\u0626\u0629 \u0631\u062c\u0644 \u0644\u062a\u0639\u064a\u0634 \u0641\u064a \u0639\u0627\u0644\u0645 \u0644\u0645 \u064a\u0645\u0646\u062d "
            "\u0627\u0644\u0646\u0633\u0627\u0621 \u0623\u064a \u0641\u0631\u0635\u0629. \u0648\u0635\u0648\u0651\u062a\u062a \u0641\u064a \u0627\u0644\u0627\u0646\u062a\u062e\u0627\u0628\u0627\u062a "
            "\u0642\u0628\u0644 20 \u0639\u0627\u0645\u064b\u0627 \u0645\u0646 \u0627\u0644\u0633\u0645\u0627\u062d \u0644\u0644\u0646\u0633\u0627\u0621 \u0628\u0627\u0644\u062a\u0635\u0648\u064a\u062a "
            "\u2014 \u0648\u062d\u0627\u0641\u0638\u062a \u0639\u0644\u0649 \u0633\u0631\u0651\u0647\u0627 \u0623\u0631\u0628\u0639\u064a\u0646 \u0639\u0627\u0645\u064b\u0627."
        ),
    },
    {
        "slug": "william-kamkwamba-windmill",
        "kind": "story",
        "title": "He Built a Windmill From Scrap \u2014 And Lit Up His Whole Village \U0001f4a1",
        "url": "https://youtube.com/shorts/W-nKdmZbgUs",
        "date": "2026-11-27",
        "desc_en": (
            "In Malawi, a 14-year-old boy had no electricity, no money, and no school. So William Kamkwamba "
            "built a windmill from scrap metal and bicycle parts. People laughed \u2014 until the lights "
            "came on. One boy. One windmill. A whole village changed forever."
        ),
        "desc_ar": (
            "\u0641\u064a \u0645\u0627\u0644\u0627\u0648\u064a\u060c \u0643\u0627\u0646 \u0635\u0628\u064a \u0641\u064a \u0627\u0644\u0631\u0627\u0628\u0639\u0629 \u0639\u0634\u0631\u0629 "
            "\u0645\u0646 \u0639\u0645\u0631\u0647 \u0628\u0644\u0627 \u0643\u0647\u0631\u0628\u0627\u0621 \u0648\u0644\u0627 \u0645\u0627\u0644 \u0648\u0644\u0627 \u0645\u062f\u0631\u0633\u0629. "
            "\u0641\u0628\u0646\u0649 \u0648\u064a\u0644\u064a\u0627\u0645 \u0643\u0627\u0645\u0643\u0648\u0627\u0645\u0628\u0627 \u0637\u0627\u062d\u0648\u0646\u0629 \u0647\u0648\u0627\u0621 "
            "\u0645\u0646 \u0627\u0644\u062e\u0631\u062f\u0629 \u0648\u0642\u0637\u0639 \u0627\u0644\u062f\u0631\u0627\u062c\u0627\u062a. \u0636\u062d\u0643 \u0627\u0644\u0646\u0627\u0633 "
            "\u2014 \u062d\u062a\u0649 \u0623\u0636\u0627\u0621\u062a \u0627\u0644\u0623\u0646\u0648\u0627\u0631. \u0635\u0628\u064a \u0648\u0627\u062d\u062f. \u0637\u0627\u062d\u0648\u0646\u0629 "
            "\u0648\u0627\u062d\u062f\u0629. \u0648\u0642\u0631\u064a\u0629 \u0643\u0627\u0645\u0644\u0629 \u062a\u063a\u064a\u0651\u0631\u062a \u0625\u0644\u0649 \u0627\u0644\u0623\u0628\u062f."
        ),
    },
    {
        "slug": "jadav-payeng-full-story",
        "kind": "story",
        "title": "The Man Who Planted a Forest \u2014 One Tree a Day for 40 Years | Jadav Payeng",
        "url": "https://youtu.be/JdfRgQXd5LA",
        "date": "2026-11-27",
        "desc_en": (
            "In 1979, in Assam, India, a flood left hundreds of snakes dead on a sandy riverbank. A "
            "sixteen-year-old boy named Jadav Payeng saw it, and he could not forget it. He planted one "
            "tree. Then another. Every single day, for forty years. Today, his forest is bigger than "
            "Central Park, and it is home to elephants, tigers, deer, and hundreds of birds. One person. "
            "One tree a day. Never underestimate a small beginning."
        ),
        "desc_ar": (
            "\u0641\u064a \u0639\u0627\u0645 1979\u060c \u0641\u064a \u0622\u0633\u0627\u0645 \u0628\u0627\u0644\u0647\u0646\u062f\u060c \u062e\u0644\u0651\u0641 "
            "\u0641\u064a\u0636\u0627\u0646 \u0645\u0626\u0627\u062a \u0627\u0644\u062b\u0639\u0627\u0628\u064a\u0646 \u0645\u064a\u062a\u0629 \u0639\u0644\u0649 \u0636\u0641\u0629 "
            "\u0631\u0645\u0644\u064a\u0629. \u0631\u0622\u0647\u0627 \u0635\u0628\u064a \u0641\u064a \u0627\u0644\u0633\u0627\u062f\u0633\u0629 \u0639\u0634\u0631\u0629 "
            "\u064a\u062f\u0639\u0649 \u062c\u0627\u062f\u0627\u0641 \u0628\u0627\u064a\u0646\u063a\u060c \u0648\u0644\u0645 \u064a\u0633\u062a\u0637\u0639 \u0646\u0633\u064a\u0627\u0646\u0647\u0627. "
            "\u0632\u0631\u0639 \u0634\u062c\u0631\u0629 \u0648\u0627\u062d\u062f\u0629. \u062b\u0645 \u0623\u062e\u0631\u0649. \u0643\u0644 \u064a\u0648\u0645\u060c \u0644\u0645\u062f\u0629 "
            "\u0623\u0631\u0628\u0639\u064a\u0646 \u0639\u0627\u0645\u064b\u0627. \u0627\u0644\u064a\u0648\u0645\u060c \u063a\u0627\u0628\u062a\u0647 \u0623\u0643\u0628\u0631 \u0645\u0646 "
            "\u0633\u0646\u062a\u0631\u0627\u0644 \u0628\u0627\u0631\u0643\u060c \u0648\u0645\u0648\u0637\u0646 \u0644\u0644\u0641\u064a\u0644\u0629 \u0648\u0627\u0644\u0646\u0645\u0648\u0631 "
            "\u0648\u0627\u0644\u063a\u0632\u0644\u0627\u0646 \u0648\u0645\u0626\u0627\u062a \u0627\u0644\u0637\u064a\u0648\u0631. \u0634\u062e\u0635 \u0648\u0627\u062d\u062f. "
            "\u0634\u062c\u0631\u0629 \u0643\u0644 \u064a\u0648\u0645. \u0644\u0627 \u062a\u0633\u062a\u0647\u0646 \u0623\u0628\u062f\u064b\u0627 \u0628\u062f\u0627\u064a\u0629 \u0635\u063a\u064a\u0631\u0629."
        ),
    },
    {
        "slug": "lawrence-anthony",
        "kind": "story",
        "title": "The Elephants Who Came to Say Goodbye | Lawrence Anthony's Full Story",
        "url": "https://youtu.be/Y0pp-lFB3oY",
        "date": "2026-11-28",
        "desc_en": (
            "Two herds of wild elephants walked for miles to mourn a man \u2014 on the exact day he died. "
            "This is the full story of Lawrence Anthony, the elephant whisperer, and the animals who "
            "refused to let him go. In 1999, a herd of wild elephants was about to be shot. Lawrence "
            "Anthony took them to his reserve, Thula Thula, and earned their trust by talking to them "
            "every day. For thirteen years he lived with them. On March 7th, 2012, he died suddenly \u2014 "
            "and that same day, two herds arrived at his house and stood mourning for two days. "
            "How did they know? Nobody can explain it."
        ),
        "desc_ar": (
            "\u0627\u0644\u0642\u0635\u0629 \u0627\u0644\u0643\u0627\u0645\u0644\u0629 \u0644\u0644\u0648\u0631\u0627\u0646\u0633 \u0623\u0646\u062a\u0648\u0646\u064a\u060c "
            "\"\u0647\u0627\u0645\u0633 \u0627\u0644\u0641\u064a\u0644\u0629\" \u0641\u064a \u062c\u0646\u0648\u0628 \u0623\u0641\u0631\u064a\u0642\u064a\u0627: "
            "\u0623\u0646\u0642\u0630 \u0642\u0637\u064a\u0639\u064b\u0627 \u0645\u0646 \u0627\u0644\u0625\u0639\u062f\u0627\u0645 \u0639\u0627\u0645 1999 \u0648\u0639\u0627\u0634 "
            "\u0645\u0639\u0647 13 \u0639\u0627\u0645\u064b\u0627\u060c \u0648\u0639\u0646\u062f\u0645\u0627 \u0645\u0627\u062a \u0641\u062c\u0623\u0629 \u0639\u0627\u0645 2012\u060c "
            "\u0633\u0627\u0631 \u0627\u0644\u0642\u0637\u064a\u0639 \u0623\u0645\u064a\u0627\u0644\u064b\u0627 \u0644\u064a\u0648\u062f\u0651\u0639\u0647 \u0641\u064a \u064a\u0648\u0645 "
            "\u0648\u0641\u0627\u062a\u0647. \u0642\u0635\u0629 \u062d\u0642\u064a\u0642\u064a\u0629 \u0639\u0646 \u0627\u0644\u0648\u0641\u0627\u0621 \u0648\u0627\u0644\u062d\u0628 "
            "\u0628\u064a\u0646 \u0627\u0644\u0625\u0646\u0633\u0627\u0646 \u0648\u0627\u0644\u062d\u064a\u0648\u0627\u0646."
        ),
    },
    {
        "slug": "relaxing-waterfall-sounds",
        "kind": "relaxation",
        "title": "1 Hour of Relaxing Waterfall Sounds for Sleep | Fall Asleep & Stay Sleeping – No Ads",
        "url": "https://youtu.be/13D4mueR1Ww",
        "date": "2026-12-02",
        "duration": "PT1H",
        "desc_en": "Fall asleep fast to the powerful sound of a waterfall in a green forest. The steady rush of water is nature's white noise — it masks background noise and helps you drift into deep, restful sleep.\n\nPerfect for: sleeping, relaxation, studying, reading, meditation.\n\nNo music, no voice, no ads — just pure nature sounds.\n\nMore relaxing sounds on this channel:\nGentle Night Rain (3 hours): https://youtu.be/8WsnrSiOyfQ\nCrackling Fireplace (1 hour): https://youtu.be/25vuf9LWZY0",
        "desc_ar": "أصوات شلال مريحة لمدة ساعة لمساعدتك على النوم العميق — بدون موسيقى، بدون صوت، بدون إعلانات. مثالية للنوم، والاسترخاء، والدراسة، والتأمل. ضع هاتفك جانبًا، وأغمض عينيك، ودع صوت الشلال يهدّئك حتى تنام. 🌊😴",
    },
    {
        "slug": "ocean-waves-sounds-for-sleep",
        "kind": "relaxation",
        "title": "1 Hour of Ocean Waves Sounds for Sleeping | Gentle Sea Sounds to Fall Asleep – No Ads",
        "url": "https://youtu.be/Ps4draePolY",
        "date": "2026-12-02",
        "duration": "PT1H",
        "desc_en": "Fall asleep to gentle ocean waves rolling onto the shore. The slow, steady rhythm of the sea calms your mind and carries you into deep sleep.\n\nPerfect for: sleeping, relaxation, studying, reading, meditation.\n\nNo music, no voice, no ads — just pure nature sounds.\n\nMore relaxing sounds on this channel:\nGentle Night Rain (3 hours): https://youtu.be/8WsnrSiOyfQ\nCrackling Fireplace (1 hour): https://youtu.be/25vuf9LWZY0",
        "desc_ar": "أصوات أمواج المحيط الهادئة لمدة ساعة لمساعدتك على النوم العميق — بدون موسيقى، بدون صوت، بدون إعلانات. مثالي للنوم، والاسترخاء، والدراسة، والتأمل. ضع هاتفك جانبًا، وأغمض عينيك، ودع صوت الأمواج يهدّئك حتى تنام. 🌊😴",
    },
    {
        "slug": "heavy-rain-thunder-sounds",
        "kind": "relaxation",
        "title": "3 Hours of Heavy Rain & Thunder Sounds for Sleeping – Black Screen | No Ads",
        "url": "https://youtu.be/pDFQB_3pIeQ",
        "date": "2026-12-02",
        "duration": "PT3H",
        "desc_en": "Fall asleep fast to heavy rain and distant thunder on a dark night. The steady downpour masks every background noise and helps you sleep deeply through the night.\n\nPerfect for: sleeping, relaxation, studying, reading, meditation.\n\nNo music, no voice, no ads — just pure nature sounds.\n\nMore relaxing sounds on this channel:\nGentle Night Rain (3 hours): https://youtu.be/8WsnrSiOyfQ\nCrackling Fireplace (1 hour): https://youtu.be/25vuf9LWZY0",
        "desc_ar": "أصوات مطر هادئ لمدة 3 ساعات لمساعدتك على النوم العميق — بدون موسيقى، بدون صوت، بدون إعلانات، وشاشة داكنة. مثالي للنوم، والاسترخاء، والدراسة، والتأمل. ضع هاتفك جانبًا، وأغمض عينيك، ودع صوت المطر يهدّئك حتى تنام. 🌧️😴",
    },
    {
        "slug": "mebai-elephant-100km",
        "kind": "story",
        "title": "She Walked 100 KM to Find Her Mother — MeBai the Elephant | Full Story 🐘",
        "url": "https://youtu.be/b-BTm4r-uHw",
        "date": "2026-12-02",
        "duration": "PT3M45S",
        "desc_en": "She was three years old when they took her mother away. Three years later, she walked a hundred kilometres through the jungle to find her again. This is the true story of MeBai — the elephant who never forgot her mother. 🐘\n\nMeBai was a baby Asian elephant in Thailand. For the first three and a half years of her life, she never left her mother's side — her mother, Mae Yui, taught her everything. In the wild, a baby elephant stays with its mother for more than ten years. MeBai got three.\n\nThen she was sold to the tourist trade. First she was put to work in an elephant show — painting, dancing, doing tricks. Then she was sent to a camp where tourists paid to ride on her back. She was still just a baby, and far too small for the work. She began to lose weight fast, until she could not carry the tourists any longer — and that is when her life was saved.\n\nShe was sent to the Elephant Nature Park in Chiang Mai, to a programme called Pamper a Pachyderm, where rescued elephants are given rest, food, and care. When she arrived she was weak and nervous, afraid of people. The keepers nursed her back to health — and then the woman who ran the park, Lek Chailert, asked a question no one had asked before: where was MeBai's mother?\n\nLek found her. Mae Yui was still alive, working at another tourist camp more than a hundred kilometres away. Lek asked the owner to let the two elephants meet — and he agreed to retire Mae Yui so they could be together again. So the park's volunteers walked MeBai there, on foot, all the way: four days, a hundred kilometres, carrying food and leading her to water. On the last day, MeBai found her mother's dung on the path — and she stopped, and stood there for a long time. She knew. Her mother was close.\n\nThen, at last, they were face to face. The two elephants did not rush together. They stood still — in silence — for half an hour. And then they began to talk, wrapping their trunks around each other, as if they had three and a half years of catching up to do. Lek wrote that MeBai became like a little baby again: she follows her mother everywhere, and at night she sleeps safely — because her mother stands over her. The park's plan is to rehabilitate them both, so that one day mother and daughter can return to the wild, free, together.\n\nChapters:\n00:00 A baby taken from her mother\n00:33 Three years of work\n01:10 Rescue at Elephant Nature Park\n01:39 The search for her mother\n01:58 The hundred-kilometre walk\n02:32 The reunion\n03:13 Together again",
        "desc_ar": "كانت مي باي فيلة آسيوية صغيرة في تايلاند، أخذوها من أمها ماي يوي وهي في الثالثة من عمرها وباعوها للعمل في السياحة — أولًا في عروض للفيلة، ثم في مخيم يركب فيه السياح على ظهرها. كانت صغيرة وضعيفة على هذا العمل، فبدأ وزنها ينقص بسرعة حتى لم تعد تستطيع حمل السياح — وهنا أنقذت حياتها. أرسلوها إلى محمية \"إليفانت نيتشر بارك\" في تشيانج ماي، حيث اعتنى بها الحراس حتى استعادت صحتها. ثم بحثت مؤسِّسة المحمية، ليك تشايليرت، عن أمها — ووجدتها تعمل في مخيم آخر على بُعد أكثر من مئة كيلومتر. وافق صاحب المخيم على تقاعد الأم، فسار المتطوعون بمي باي إليها سيرًا على الأقدام: أربعة أيام ومئة كيلومتر. وعندما التقتا أخيرًا، وقفتا صامتتين نصف ساعة، ثم تعانقتا بخرطوميهما وكأنهما تعوّضان ثلاث سنوات ونصف من الفراق. واليوم تعيشان معًا في المحمية، والخطة أن تعودا إلى البرية حرّتين معًا.",
    },
    {
        "slug": "chhouk-elephant-17-shoes",
        "kind": "story",
        "title": "A Baby Elephant Lost His Foot — He's Had 17 New Shoes Since | Tales Without Borders",
        "url": "https://youtu.be/XLxBabVQRJg",
        "date": "2026-12-09",
        "duration": "PT8M42S",
        "desc_en": "A baby elephant lost his foot to a poacher's snare — then humans built him a new one. He's had seventeen new shoes since. This is the true story of Chhouk, the Cambodian elephant who walks on a prosthetic foot. 🐘\n\nIn March 2007, a patrol in the Srepok Wilderness Area of Mondulkiri, Cambodia, found a baby Asian elephant wandering alone. His name is Chhouk — lotus, in Khmer. A poacher's snare had cut off his foot, and the wound was badly infected. He was a tiny orphan, and the rescuers thought he was sure to die. Nick Marx, of Wildlife Alliance, stayed with him in the forest and slept in a hammock beside him for a week, hand-feeding him, because the little elephant was too frightened to be left alone. Then the team carried Chhouk sixteen kilometres through the jungle — three hours on a truck — to the Phnom Tamao Wildlife Rescue Centre, where vets cleaned his wound week after week. One keeper, Mr Tham, slept beside him every night, like a surrogate mother. And another rescued elephant, Lucky, adopted him as her little brother. But with one leg shorter than the others, Chhouk tired quickly, and his right leg began to bow outwards. Someone had to build him a foot — and in all of Cambodia, no one had ever done it. Only one person would try: Cathy McConnell, of the Cambodian School of Prosthetics and Orthotics. On the 28th of March, 2009, they fitted his first prosthetic foot — human prosthetic materials on a base of car tyre — and Chhouk accepted it at once, and walked. Today, Chhouk is a healthy adult elephant at Phnom Tamao. His shoe has two parts — a soft inside shoe and a hard outside shoe with a tractor tyre on the bottom — and he gets a new one about every six months. Seventeen so far — and counting. Some feet are lost. But some lives are rebuilt, one shoe at a time.\n\nChapters:\n00:00 The Snare\n00:38 Found Alone\n02:03 A Week in a Hammock\n02:34 Sixteen Kilometres\n03:05 Healing at Phnom Tamao\n04:11 The Foot No One Could Build\n04:47 The First Shoe\n07:00 Seventeen Shoes and Counting\n\nSource: Wildlife Alliance / University of Salford / Phnom Penh Post — verified before telling.",
        "desc_ar": "قصة حقيقية من كمبوديا: في مارس 2007، عثرت دورية في غابات موندولكيري على فيل آسيوي صغير وحيد، فقد قدمه في فخ صياد، والجرح ملتهب بشدة. اسمه تشوك، أي زهرة اللوتس. بقي معه المنقذ نيك ماركس أسبوعًا كاملًا، ينام في أرجوحة بجانبه ويطعمه بيده. ثم نقلوه ستة عشر كيلومترًا عبر الغابة إلى مركز فنوم تاماو لإنقاذ الحياة البرية، حيث نظّف الأطباء جرحه أسبوعًا بعد أسبوع. وتبنّته الفيلة لاكي كأخ صغير لها. لكن بساق أقصر من باقي ساقيه، كان يتعب بسرعة، فكان لا بد من صنع قدم له — ولم يسبق لأحد في كمبوديا أن فعل ذلك. تطوعت كاثي ماكونيل، من المدرسة الكمبودية للأطراف الصناعية، فصنعت له قدمًا اصطناعية من مواد الأطراف البشرية على قاعدة من إطار سيارة. وُضعت في 28 مارس 2009، فقبلها تشوك فورًا ومشى. واليوم، تشوك فيل بالغ بصحة جيدة في فنوم تاماو، يرتدي حذاءه ليلًا ونهارًا، ويحصل على حذاء جديد كل ستة أشهر تقريبًا. سبعة عشر حذاءً حتى الآن — والعدد مستمر. بعض الأقدام تُفقد، لكن بعض الأرواح تُبنى من جديد، حذاءً بعد حذاء.",
    },
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
YOUTUBE_RE = re.compile(
    r"https?://(?:www\.)?(?:youtube\.com/(?:shorts/|watch\?v=)|youtu\.be/)"
    r"([A-Za-z0-9_-]{11})"
)
DAY_DATE_RE = re.compile(r"Day\s+(\d+)\s*\((\d{4}-\d{2}-\d{2})\)")
DATE_RE = re.compile(r"(20\d{2}-\d{2}-\d{2})")
# Day number -> publish date of the 10-day challenge.
# Day 1 = 2026-11-28 ... Day 4 = 2026-12-01, Day 5 = 2026-12-02, etc.
DAY_DATES = {}
for d in range(1, 11):
    if d == 1:
        DAY_DATES[str(d)] = "2026-11-28"
    elif d == 2:
        DAY_DATES[str(d)] = "2026-11-29"
    elif d == 3:
        DAY_DATES[str(d)] = "2026-11-30"
    else:
        DAY_DATES[str(d)] = f"2026-12-0{d - 3}"


def video_id(url):
    m = YOUTUBE_RE.search(url)
    return m.group(1) if m else ""


def slugify(text, max_len=60):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:max_len].strip("-") or "video"


def esc(text):
    return html.escape(text, quote=True)


def paragraphs(text):
    """Plain text with blank-line separated paragraphs -> <p> blocks."""
    out = []
    for para in text.split("\n\n"):
        para = para.strip()
        if para:
            out.append("<p>" + esc(para).replace("\n", "<br>") + "</p>")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Page template (same dark look as index.html)
# ---------------------------------------------------------------------------
PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title_esc} | Tales Without Borders</title>
<meta name="description" content="{meta_desc_esc}">
<link rel="canonical" href="{page_url}">
<meta property="og:type" content="video.other">
<meta property="og:site_name" content="Tales Without Borders">
<meta property="og:title" content="{title_esc}">
<meta property="og:description" content="{meta_desc_esc}">
<meta property="og:url" content="{page_url}">
<meta property="og:video" content="{embed_url}">
<meta property="og:image" content="{thumb_url}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{title_esc}">
<meta name="twitter:description" content="{meta_desc_esc}">
<meta name="twitter:image" content="{thumb_url}">
<script type="application/ld+json">
{json_ld}
</script>
<style>
body{{margin:0;font-family:Arial,Helvetica,sans-serif;background:#0f0f0f;color:#f1f1f1}}
header{{background:#1a1a2e;padding:28px 20px;text-align:center}}
header .site-title{{margin:0 0 8px;font-size:28px;font-weight:bold}}
header p{{margin:0;color:#c9c9d6;max-width:640px;margin-left:auto;margin-right:auto;line-height:1.5}}
main{{max-width:720px;margin:0 auto;padding:20px}}
a{{color:#8ab4ff}}
.card{{background:#1e1e28;border-radius:12px;padding:18px;margin:16px 0}}
.card h2{{margin:0 0 6px;font-size:19px}}
.card p{{margin:0 0 10px;color:#c9c9d6;line-height:1.55}}
.btn{{display:inline-block;background:#c00;color:#fff;text-decoration:none;padding:12px 22px;border-radius:24px;font-weight:bold}}
.video{{position:relative;padding-bottom:56.25%;height:0;overflow:hidden;border-radius:12px;margin:16px 0}}
.video iframe{{position:absolute;top:0;left:0;width:100%;height:100%;border:0}}
.ar{{direction:rtl;text-align:right}}
footer{{text-align:center;color:#888;padding:20px;font-size:13px}}
nav{{text-align:center;padding:12px 0}}
nav a{{margin:0 10px}}
</style>
</head>
<body>
<header>
<div class="site-title"><a href="{site_url}/" style="color:#f1f1f1;text-decoration:none">🌍 Tales Without Borders</a></div>
<p>Inspiring true stories, folktales and bedtime stories from around the world — told without a face, in English, for everyone.</p>
</header>
<main>
<h1>{title_esc}</h1>
<div class="video"><iframe loading="lazy" src="{embed_url}" title="{title_esc}" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" allowfullscreen></iframe></div>
<div class="card">
{desc_en_html}
</div>
{ar_block}
<p style="text-align:center"><a class="btn" href="{watch_url}">▶ Watch on YouTube</a></p>
<nav>
<a href="{site_url}/">← All videos</a>
<a href="{channel_url}">YouTube channel</a>
<a href="{store_url}">🛍️ Home Shopping deals</a>
</nav>
{related_block}
</main>
<footer>Tales Without Borders · <a href="{channel_url}">https://www.youtube.com/@TalesWithoutBordertv</a></footer>
</body>
</html>
"""


def build_page(v, all_videos=None):
    vid = video_id(v["url"])
    page_url = f"{SITE_URL}/videos/{v['slug']}.html"
    embed_url = f"https://www.youtube.com/embed/{vid}"
    thumb_url = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
    first_para = v["desc_en"].split("\n\n")[0]
    meta_desc = first_para[:155]
    if len(first_para) > 155:  # cut at a word boundary, not mid-word
        meta_desc = meta_desc.rsplit(" ", 1)[0]
    ld = {
        "@context": "https://schema.org",
        "@type": "VideoObject",
        "name": v["title"],
        "description": v["desc_en"].split("\n\n")[0],
        "thumbnailUrl": thumb_url,
        "embedUrl": embed_url,
        "contentUrl": v["url"],
        "inLanguage": "en",
        "isPartOf": {"@type": "WebSite", "name": "Tales Without Borders",
                     "url": SITE_URL},
        "author": {"@type": "Organization", "name": "Tales Without Borders",
                   "url": CHANNEL_URL},
    }
    if v.get("date"):
        ld["uploadDate"] = v["date"]
    if v.get("duration"):
        ld["duration"] = v["duration"]
    ar_block = ""
    if v.get("desc_ar"):
        ar_block = (
            '<div class="card ar">\n<h2>\u0627\u0644\u0642\u0635\u0629 \u0628\u0627\u0644\u0639\u0631\u0628\u064a\u0629</h2>\n'
            + paragraphs(v["desc_ar"])
            + "\n</div>"
        )
    # Related videos: up to 3 others of the same kind, newest first —
    # internal links so no video page is a dead end.
    related_block = ""
    if all_videos:
        rel = [o for o in all_videos
               if o["slug"] != v["slug"] and o["kind"] == v["kind"]]
        rel.sort(key=lambda o: (o.get("date") or "", o["slug"]), reverse=True)
        rel = rel[:3]
        if rel:
            links = "\n".join(
                f'<li><a href="{SITE_URL}/videos/{o["slug"]}.html">'
                f"{esc(o['title'])}</a></li>" for o in rel
            )
            related_block = (
                '<div class="card">\n<h2>More from Tales Without Borders</h2>\n'
                "<ul>\n" + links + "\n</ul>\n</div>"
            )
    return PAGE_TEMPLATE.format(
        title_esc=esc(v["title"]),
        meta_desc_esc=esc(meta_desc),
        page_url=page_url,
        embed_url=embed_url,
        thumb_url=thumb_url,
        json_ld=json.dumps(ld, ensure_ascii=False, indent=2),
        watch_url=v["url"],
        site_url=SITE_URL,
        channel_url=CHANNEL_URL,
        store_url=STORE_URL,
        desc_en_html=paragraphs(v["desc_en"]),
        ar_block=ar_block,
        related_block=related_block,
    )


# ---------------------------------------------------------------------------
# Tracker parsing (for --all) and day5-nature pickup
# ---------------------------------------------------------------------------
def parse_tracker(path):
    """Extract {video_id: (title, date, line-text)} from the tracker file."""
    found = {}
    if not os.path.exists(path):
        print(f"tracker not found: {path}")
        return found
    current_date = "2026-11-27"
    with open(path, encoding="utf-8") as f:
        for line in f:
            dm = DAY_DATE_RE.search(line)
            if dm:
                current_date = DAY_DATES.get(dm.group(1), dm.group(2))
            for m in YOUTUBE_RE.finditer(line):
                vid = m.group(1)
                if vid in found:
                    continue
                # Title: text right after the URL, after an em/en dash.
                rest = line[m.end():].strip()
                title = ""
                tm = re.match(r"^[\u2014\u2013-]\s*\"?([^\"\n]{8,120})", rest)
                if tm:
                    title = tm.group(1).strip().rstrip("\"").strip()
                    title = re.sub(r"\s*\(.*?\)\s*$", "", title)
                if not title:
                    # Fallback: a quoted title elsewhere on the same line.
                    qm = re.search(r"\"([^\"]{8,120})\"", line)
                    title = qm.group(1) if qm else vid
                found[vid] = {"title": title, "date": current_date,
                              "url": m.group(0)}
    return found


def parse_nature_folders():
    """Day-5 nature videos that already have a YouTube URL in metadata."""
    out = []
    if not os.path.isdir(NATURE_BASE):
        return out
    for name in sorted(os.listdir(NATURE_BASE)):
        if not name.startswith("day5-nature-"):
            continue
        folder = os.path.join(NATURE_BASE, name)
        meta_path = os.path.join(folder, "metadata.md")
        title_path = os.path.join(folder, "title.txt")
        if not (os.path.exists(meta_path) and os.path.exists(title_path)):
            continue
        meta = open(meta_path, encoding="utf-8", errors="replace").read()
        m = YOUTUBE_RE.search(meta)
        if not m:
            print(f"skip nature folder {name}: no YouTube URL yet")
            continue
        title = open(title_path, encoding="utf-8").read().strip().splitlines()[0]
        desc_path = os.path.join(folder, "description.txt")
        desc = ""
        if os.path.exists(desc_path):
            desc = open(desc_path, encoding="utf-8").read().strip()
        out.append({
            "slug": slugify(title)[:60] or name,
            "kind": "relaxation",
            "title": title,
            "url": m.group(0),
            "date": "2026-12-02",
            "desc_en": desc.split("\n\n")[0] if desc else title,
            "desc_ar": "",
        })
    return out


# ---------------------------------------------------------------------------
# Sitemap + index.html
# ---------------------------------------------------------------------------
def build_llms(videos):
    """llms.txt: plain-text index of the channel for AI search engines
    (ChatGPT / Perplexity / Claude). Not required by Google; harmless there."""
    lines = [
        "# Tales Without Borders",
        "",
        "> A faceless YouTube channel sharing inspiring true stories, folktales "
        "and bedtime stories from around the world — in English, with Arabic "
        "summaries — plus long sleep and relaxation sound videos (rain, "
        "fireplace, waterfall, ocean waves). New videos every day.",
        "",
        f"- Channel: {CHANNEL_URL}",
        f"- Site: {SITE_URL}/",
        f"- Store: {STORE_URL}",
        "",
        "## Videos",
        "",
    ]
    for v in videos:
        kind = "Sleep & relaxation" if v["kind"] == "relaxation" else "True story"
        lines.append(
            f"- [{v['title']}]({SITE_URL}/videos/{v['slug']}.html) "
            f"({kind}; watch: {v['url']})"
        )
    lines += ["", "## About",
              "",
              "Tales Without Borders tells real, verified true stories — "
              "people who overcame impossible odds, animals who showed "
              "extraordinary loyalty, and moments that changed history. "
              "Every story is checked against reliable sources before it is told."]
    return "\n".join(lines) + "\n"


def build_sitemap(videos):
    today = date.today().isoformat()
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
             "  <url>",
             f"    <loc>{SITE_URL}/</loc>",
             f"    <lastmod>{today}</lastmod>",
             "    <changefreq>daily</changefreq>",
             "    <priority>1.0</priority>",
             "  </url>"]
    for v in videos:
        lines += ["  <url>",
                  f"    <loc>{SITE_URL}/videos/{v['slug']}.html</loc>",
                  f"    <lastmod>{v.get('date') or today}</lastmod>",
                  "    <changefreq>monthly</changefreq>",
                  "    <priority>0.8</priority>",
                  "  </url>"]
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def update_index(videos):
    """Rewrite the video list section + ItemList JSON-LD on index.html."""
    path = os.path.join(SITE_DIR, "index.html")
    text = open(path, encoding="utf-8").read()

    relax = [v for v in videos if v["kind"] == "relaxation"]
    stories = [v for v in videos if v["kind"] != "relaxation"]

    def link_list(items):
        return "\n".join(
            f'<li><a href="videos/{v["slug"]}.html">{esc(v["title"])}</a></li>'
            for v in items
        )

    section = (
        "<!-- VIDEO-PAGES:START -->\n"
        '<div class="card">\n<h2>\U0001f3ac Watch the videos</h2>\n'
    )
    if relax:
        section += "<h3>\U0001f634 Sleep &amp; Relaxation</h3>\n<ul>\n" + link_list(relax) + "\n</ul>\n"
    if stories:
        section += "<h3>\u2b50 Most-loved true stories</h3>\n<ul>\n" + link_list(stories) + "\n</ul>\n"
    section += "</div>\n<!-- VIDEO-PAGES:END -->"

    start_m = re.search(r"<!-- VIDEO-PAGES:START -->", text)
    end_m = re.search(r"<!-- VIDEO-PAGES:END -->", text)
    if start_m and end_m:
        text = text[:start_m.start()] + section + text[end_m.end():]
    else:
        # Insert before the About card.
        anchor = '<div class="card">\n<h2>About the channel</h2>'
        if anchor in text:
            text = text.replace(anchor, section + "\n\n" + anchor, 1)
        else:
            text = text.replace("</main>", section + "\n</main>", 1)

    # Regenerate the ItemList JSON-LD with every known video.
    items = []
    for i, v in enumerate(videos, 1):
        item = {
            "@type": "VideoObject",
            "position": i,
            "name": v["title"],
            "description": v["desc_en"].split("\n\n")[0][:200],
            "thumbnailUrl": f"https://i.ytimg.com/vi/{video_id(v['url'])}/hqdefault.jpg",
            "uploadDate": v.get("date") or "2026-11-27",
            "inLanguage": "en",
            "contentUrl": v["url"],
            "isPartOf": {"@type": "WebSite", "name": "Tales Without Borders",
                         "url": CHANNEL_URL},
        }
        if v.get("duration"):
            item["duration"] = v["duration"]
        items.append(item)
    itemlist = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Tales Without Borders \u2014 Videos",
        "itemListElement": items,
    }
    new_block = ('<script type="application/ld+json">\n'
                 + json.dumps(itemlist, ensure_ascii=False, indent=2)
                 + "\n</script>")
    text = re.sub(
        r'<script type="application/ld\+json">\s*\{[^<]*?"@type":\s*"ItemList".*?</script>',
        lambda _: new_block, text, count=1, flags=re.S)
    open(path, "w", encoding="utf-8").write(text)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true",
                    help="also build pages for every video in the tracker")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    videos = list(VIDEOS)
    seen_slugs = {v["slug"] for v in videos}
    seen_ids = {video_id(v["url"]) for v in videos}

    if args.all:
        parsed = parse_tracker(TRACKER)
        for vid, info in parsed.items():
            if vid in seen_ids:
                continue
            slug = slugify(info["title"])
            base, n = slug, 2
            while slug in seen_slugs:
                slug = f"{base}-{n}"
                n += 1
            videos.append({
                "slug": slug, "kind": "story", "title": info["title"],
                "url": info["url"], "date": info["date"],
                "desc_en": info["title"], "desc_ar": "",
            })
            seen_slugs.add(slug)
            seen_ids.add(vid)
        for nv in parse_nature_folders():
            if video_id(nv["url"]) in seen_ids:
                continue
            videos.append(nv)
            seen_slugs.add(nv["slug"])
            seen_ids.add(video_id(nv["url"]))
    else:
        # Still report nature folders that are not ready yet.
        parse_nature_folders()

    videos.sort(key=lambda v: (v.get("date") or "", v["slug"]))
    videos_dir = os.path.join(SITE_DIR, "videos")
    os.makedirs(videos_dir, exist_ok=True)

    created, updated = [], []
    for v in videos:
        out_path = os.path.join(videos_dir, v["slug"] + ".html")
        content = build_page(v, videos)
        existed = os.path.exists(out_path)
        old = open(out_path, encoding="utf-8").read() if existed else None
        if args.dry_run:
            print(("update " if existed else "create ") + out_path)
            continue
        open(out_path, "w", encoding="utf-8").write(content)
        if not existed:
            created.append(out_path)
        elif old != content:
            updated.append(out_path)

    if not args.dry_run:
        open(os.path.join(SITE_DIR, "sitemap.xml"), "w",
             encoding="utf-8").write(build_sitemap(videos))
        open(os.path.join(SITE_DIR, "llms.txt"), "w",
             encoding="utf-8").write(build_llms(videos))
        update_index(videos)

    print(f"videos: {len(videos)} "
          f"({sum(1 for v in videos if v['kind'] == 'relaxation')} relaxation, "
          f"{sum(1 for v in videos if v['kind'] != 'relaxation')} stories)")
    print(f"pages created: {len(created)}, updated: {len(updated)}")
    for p in created:
        print("  + " + os.path.relpath(p, SITE_DIR))
    for p in updated:
        print("  ~ " + os.path.relpath(p, SITE_DIR))
    if not args.dry_run:
        print("sitemap.xml + index.html regenerated")


if __name__ == "__main__":
    main()
