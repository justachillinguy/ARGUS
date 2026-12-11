# Precision follow-up (Android standalone development branch)

This patch improves existing behavior; it does not certify full collector parity.

- The existing email exposure collector uses XposedOrNot instead of the optional HIBP account API. Hudson Rock's existing metadata-only check remains separate. Provider errors and rate limits must not be interpreted as clean exposure results. XposedOrNot details are no longer silently capped at 60 records; the existing response-size protection still applies. No raw provider metrics or credential material is retained from the analytics response.
- A consumer email domain is not a publisher identifier. App-store collection no longer derives a search term from the email domain. Use public official publisher information or authorized developer records.
- Android's explicit App Store ID lookup reports mismatched nonempty responses as partial, and bounded Digital Asset Links results disclose truncation.

These changes do not expose additional personal lookup endpoints in the embedded worker. The public catalog used by the separate universal breach collector is unchanged. Android's supported live steps remain those listed by the embedded worker. Verify the new tests and existing suite before merging or shipping, and test the actual APK on ARM64 before a production claim.

Provider documentation: https://xposedornot.com/api_doc
