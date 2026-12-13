# Copyright 2026 Daniel Cejudo Echeverry
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Assets imported before 19.0.1.4.0 carry the ISIN as placeholder ticker.

Mark them as pending so the background job resolves their Yahoo ticker.
"""

import logging

from odoo.tools import SQL

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    cr.execute(
        SQL(
            """
        UPDATE investing_company
           SET ticker_state = 'pending'
         WHERE isin IS NOT NULL
           AND ticker = isin
        """
        )
    )
    _logger.info(
        "investing: %s imported assets marked for ticker resolution", cr.rowcount
    )
