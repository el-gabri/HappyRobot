"""Exact TMS wire bytes captured from the live server on 2026-11-18 (padding preserved)."""

QUERY_LINE_LD01146 = b'LOAD_ID:LD01146     |ORIG_CITY:Baltimore                     |ORIG_STATE:MD|ORIG_ZIP:21202|DEST_CITY:Jersey City                   |DEST_STATE:NJ|DEST_ZIP:07302|PICKUP_DT:20261122184400|EQTYPE:DRY_VAN   |RATE:523     |MILES:168   |STATUS:OPEN    '
QUERY_LINE_LD01164 = b'LOAD_ID:LD01164     |ORIG_CITY:Toledo                        |ORIG_STATE:OH|ORIG_ZIP:43604|DEST_CITY:Denver                        |DEST_STATE:CO|DEST_ZIP:80202|PICKUP_DT:20261125155600|EQTYPE:DRY_VAN   |RATE:3477    |MILES:1129  |STATUS:OPEN    '
GET_LINE_LD01164 = b'LOAD_ID:LD01164     |ORIG_CITY:Toledo                        |ORIG_STATE:OH|ORIG_ZIP:43604|DEST_CITY:Denver                        |DEST_STATE:CO|DEST_ZIP:80202|PICKUP_DT:20261125155600|DELIVERY_DT:20261128155600|EQTYPE:DRY_VAN   |RATE:3477    |WEIGHT:29680   |COMMODITY:Auto Parts                    |PIECES:21    |MILES:1129  |DIMS:49ft x 8ft x 9ft              |NOTES:Lumper on receiver. Driver pays, will reimburse with receipt.                                                           |STATUS:OPEN    |MAX_BUY:4072    '
GET_LINE_LD01146_BLANK_NOTES = b'LOAD_ID:LD01146     |ORIG_CITY:Baltimore                     |ORIG_STATE:MD|ORIG_ZIP:21202|DEST_CITY:Jersey City                   |DEST_STATE:NJ|DEST_ZIP:07302|PICKUP_DT:20261122184400|DELIVERY_DT:20261124134400|EQTYPE:DRY_VAN   |RATE:523     |WEIGHT:17297   |COMMODITY:Beverages                     |PIECES:2     |MILES:168   |DIMS:45ft x 8ft x 9ft              |NOTES:                                                                                                                        |STATUS:OPEN    |MAX_BUY:624     '

CRLF = b"\r\n"
END = b"END\r\n"
QUERY_TWO = QUERY_LINE_LD01146 + CRLF + QUERY_LINE_LD01164 + CRLF + END
GET_LD01164 = GET_LINE_LD01164 + CRLF + END
GET_LD01146_BLANK_NOTES = GET_LINE_LD01146_BLANK_NOTES + CRLF + END
GET_NO_MAX_BUY = GET_LD01164.replace(b"|MAX_BUY:4072    ", b"")
QUERY_PARTIAL = QUERY_LINE_LD01146 + CRLF + QUERY_LINE_LD01164 + CRLF
JUNK = b"EN|XD\r\n"
INJECTED = QUERY_TWO.replace(
    b"DEST_CITY:Jersey City                   |", b"DEST_CITY:Jersey City         |XX        |", 1
)
SHORT_WIDTH = QUERY_TWO.replace(
    b"DEST_CITY:Jersey City                   |", b"DEST_CITY:Jersey City           |", 1
)
BAD_RATE = QUERY_TWO.replace(b"RATE:523     ", b"RATE:52a     ", 1)
DUPLICATE = QUERY_LINE_LD01146 + CRLF + QUERY_LINE_LD01146 + CRLF + END
UNKNOWN_KEY = QUERY_LINE_LD01146 + b"|FOO:BAR" + CRLF + END
