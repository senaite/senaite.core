Samples listing analysis filter chips
-------------------------------------

The analyses column of the samples listing shows each analysis keyword as a
chip. Clicking a chip filters the listing by that analysis, and its tooltip
says so in the user's language. The chip is rendered in unicode, also when
the translation of its tooltip has non-ASCII characters (e.g. Spanish
"análisis").

Running this test from the buildout directory:

    bin/test test_textual_doctests -t SamplesListingKeywordFilter


Test Setup
..........

Imports:

    >>> from bika.lims import api
    >>> from senaite.core.browser.samples.view import SamplesView
    >>> from zope.component import getGlobalSiteManager
    >>> from zope.component import queryUtility
    >>> from zope.i18n.interfaces import ITranslationDomain
    >>> from zope.i18n.simpletranslationdomain import SimpleTranslationDomain

Variables:

    >>> portal = self.portal
    >>> request = api.get_request()
    >>> view = SamplesView(portal, request)


Chips in English
................

An inactive chip invites to filter by the analysis:

    >>> chip = view.render_keyword_filter_chip("Fe", [])
    >>> isinstance(chip, unicode)
    True
    >>> chip
    u'<a href="..." class="analysis-keyword-filter" title="Filter samples by this analysis" style="text-decoration:none"><code>Fe</code></a>'

An active chip offers to remove the analysis from the filter:

    >>> chip = view.render_keyword_filter_chip("Fe", ["Fe"])
    >>> chip
    u'<a href="..." class="analysis-keyword-filter active" title="Remove this analysis from the filter" style="text-decoration:none;font-weight:bold"><code>Fe</code></a>'


Chips with a non-ASCII translation
..................................

Translate the tooltips into Spanish, as the Spanish catalog does:

    >>> gsm = getGlobalSiteManager()
    >>> original_domain = queryUtility(ITranslationDomain, name="senaite.core")
    >>> spanish = SimpleTranslationDomain("senaite.core", {
    ...     ("es", u"Filter samples by this analysis"):
    ...         u"Filtrar muestras por este an\xe1lisis",
    ...     ("es", u"Remove this analysis from the filter"):
    ...         u"Quitar este an\xe1lisis del filtro",
    ... })
    >>> gsm.registerUtility(spanish, ITranslationDomain, name="senaite.core")

Switch the language of the request to Spanish, as when the user picks it:

    >>> binding = request.get("LANGUAGE_TOOL")
    >>> original_language = binding.LANGUAGE
    >>> binding.LANGUAGE = "es"

The inactive chip carries the Spanish tooltip:

    >>> chip = view.render_keyword_filter_chip("Fe", [])
    >>> isinstance(chip, unicode)
    True
    >>> u'title="Filtrar muestras por este an\xe1lisis"' in chip
    True

So does the active one:

    >>> chip = view.render_keyword_filter_chip("Fe", ["Fe"])
    >>> u'title="Quitar este an\xe1lisis del filtro"' in chip
    True

A keyword given as a byte string is rendered as well:

    >>> chip = view.render_keyword_filter_chip(b"Fe", [])
    >>> u"<code>Fe</code>" in chip
    True

Restore the original translations and language:

    >>> gsm.unregisterUtility(spanish, ITranslationDomain, name="senaite.core")
    True
    >>> if original_domain is not None:
    ...     gsm.registerUtility(original_domain, ITranslationDomain,
    ...                         name="senaite.core")
    >>> binding.LANGUAGE = original_language
    >>> chip = view.render_keyword_filter_chip("Fe", [])
    >>> u'title="Filter samples by this analysis"' in chip
    True
