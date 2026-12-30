"""Sela's job pages (selacloud.com/careers/...), whose form is made with Elementor. The page has the site's contact form
too, made the same way: the job's is the one that takes a file."""
from __future__ import annotations

import re

from backend.apply.sites.job_form import JobForm


class Sela(JobForm):
    key = "sela"
    name = "Sela"
    jobs = re.compile(r"selacloud\.com/careers/[^/?]+/?\?")
    form = "form.elementor-form:has(input[type=file])"
