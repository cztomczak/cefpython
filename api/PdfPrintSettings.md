[API categories](API-categories.md) | [API index](API-index.md)


# PDF print settings


Table of contents:
* [Introduction](#introduction)
* [Settings](#settings)
  * [landscape](#landscape)
  * [print_background](#print_background)
  * [scale](#scale)
  * [paper_width](#paper_width)
  * [paper_height](#paper_height)
  * [prefer_css_page_size](#prefer_css_page_size)
  * [margin_type](#margin_type)
  * [margin_top](#margin_top)
  * [margin_right](#margin_right)
  * [margin_bottom](#margin_bottom)
  * [margin_left](#margin_left)
  * [page_ranges](#page_ranges)
  * [display_header_footer](#display_header_footer)
  * [header_template](#header_template)
  * [footer_template](#footer_template)
  * [generate_tagged_pdf](#generate_tagged_pdf)
  * [generate_document_outline](#generate_document_outline)


## Introduction

This dictionary of settings can be passed to
[Browser](Browser.md).PrintToPDF(). All the settings are optional. Most of
them correspond to parameters of the DevTools
[Page.printToPDF](https://chromedevtools.github.io/devtools-protocol/tot/Page/#method-printToPDF)
method.

An unknown key raises ValueError, and a value of the wrong type raises
TypeError or ValueError.


## Settings


### landscape

(bool) Default: False.

True for landscape mode, False for portrait mode.


### print_background

(bool) Default: False.

Print background graphics.


### scale

(float) Default: 1.0.

The scale of the page contents, from 0.1 to 2 (for example 0.5 is 50%).
A value less than or equal to zero is the same as 1.0. A value out of
range makes printing fail.


### paper_width

(float) Output paper width in inches. If `paper_width` or `paper_height`
is less than or equal to zero, the paper size is letter (8.5 x 11 inches).


### paper_height

(float) Output paper height in inches. See `paper_width`.


### prefer_css_page_size

(bool) Default: False.

Prefer the page size defined by the CSS `@page` rule. Otherwise the
content is scaled to fit the paper size.


### margin_type

(int) Default: cef.PDF_PRINT_MARGIN_DEFAULT.

  * `cef.PDF_PRINT_MARGIN_DEFAULT` - default margins of 1 cm (about 0.4 inches)
  * `cef.PDF_PRINT_MARGIN_NONE` - no margins
  * `cef.PDF_PRINT_MARGIN_CUSTOM` - use `margin_top`, `margin_right`,
    `margin_bottom` and `margin_left`. A margin that is not set is 0.

Any other value raises ValueError.


### margin_top

(float) Top margin in inches. Used only with `cef.PDF_PRINT_MARGIN_CUSTOM`.


### margin_right

(float) Right margin in inches. Used only with `cef.PDF_PRINT_MARGIN_CUSTOM`.


### margin_bottom

(float) Bottom margin in inches. Used only with `cef.PDF_PRINT_MARGIN_CUSTOM`.


### margin_left

(float) Left margin in inches. Used only with `cef.PDF_PRINT_MARGIN_CUSTOM`.


### page_ranges

(string) The pages to print, one-based, for example "1-5, 8, 11-13".
Pages are printed in the document order, and no more than once. Default is
an empty string, which prints the whole document. Printing fails if no page
is left to print, or if a range starts after it ends.


### display_header_footer

(bool) Default: False.

Display the header and the footer. See `header_template` and
`footer_template`.


### header_template

(string) HTML template of the page header. Used only if
`display_header_footer` is True. These classes inject the printing values:

  * `date` - formatted print date
  * `title` - document title
  * `url` - document location
  * `pageNumber` - current page number
  * `totalPages` - total pages in the document

For example `<span class="title"></span>` is a span with the title.


### footer_template

(string) HTML template of the page footer. Used only if
`display_header_footer` is True. Same format as `header_template`.


### generate_tagged_pdf

(bool) Default: False.

Generate a tagged (accessible) PDF.


### generate_document_outline

(bool) Default: False.

Generate a document outline. Used only if `generate_tagged_pdf` is True.
