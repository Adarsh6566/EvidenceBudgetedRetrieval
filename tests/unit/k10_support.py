"""Shared, cached builders for the K10 tests (not a test module): the medium world, the experiment population and one full run."""

import functools
import json
import os

from ebr.experiment import runner as R
from ebr.questions import render as RN
from ebr.render import plan as P
from ebr.world import generate as g

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))


def load(name):
    with open(os.path.join(REPO, "tests", "fixtures", name), encoding="utf-8") as handle:
        return json.load(handle)


@functools.lru_cache(maxsize=1)
def world():
    return g.generate_world(load("medium_config.json"), R.DEFAULT_SEEDS["world"])


def pool():
    return P.parse_pool(load("toy_pool.json"))


def lexicon():
    return load("toy_attribute_lexicon.json")


def wording():
    return RN.parse_templates(load("toy_question_templates.json"))


@functools.lru_cache(maxsize=1)
def population():
    return R.build_population(world(), pool(), wording())


@functools.lru_cache(maxsize=1)
def result():
    return R.run_experiment(population(), lexicon())
