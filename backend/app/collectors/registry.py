from app.collectors.base import Collector
from app.collectors.domain import (
    DNSCollector, RDAPCollector, CertificateTransparencyCollector,
    TLSCollector, WebMetadataCollector, WebSocialCollector, IPCatalogCollector, EmailDNSCollector,
)
from app.collectors.network import IPGeolocationCollector, IPInternetDBCollector, IPOpenPortsCollector
from app.collectors.social import UsernamePlatformsCollector, UsernameConnectionsCollector
from app.collectors.social_extractors import SocialDeepExtractorCollector
from app.collectors.breach_osint import UniversalBreachCollector
from app.collectors.email_osint import EmailBreachCollector, EmailPlatformsCollector
from app.collectors.image_osint import ImageOSINTCollector
from app.collectors.web_osint import WebFootprintCollector, PublicWebDiscoveryCollector
from app.collectors.phone_osint import PhoneIntelCollector
from app.collectors.crypto_osint import CryptoBlockchainCollector
from app.collectors.threat_intel import ThreatIntelCollector
from app.collectors.apps_osint import AppStoreCollector
from app.collectors.dorks_osint import DorksOSINTCollector
from app.collectors.github_osint import GitHubDeepCollector
from app.collectors.google_osint import (
    GoogleDrivePublicCollector, GoogleEcosystemCollector, GoogleGaiaCollector, GoogleSpiderDALCollector,
)
from app.collectors.name_osint import NameIdentityCollector, SocialSearchCollector
from app.collectors.indicators_osint import (
    ASNCollector, HashIntelCollector, CertificateFingerprintCollector,
    URLIntelligenceCollector, OrganizationIntelCollector, VulnerabilityEnrichmentCollector,
)

COLLECTORS: dict[str, Collector] = {
    collector.module_id: collector for collector in (
        DNSCollector(),
        RDAPCollector(),
        CertificateTransparencyCollector(),
        TLSCollector(),
        WebMetadataCollector(),
        WebSocialCollector(),
        WebFootprintCollector(),
        URLIntelligenceCollector(),
        IPCatalogCollector(),
        IPGeolocationCollector(),
        IPInternetDBCollector(),
        IPOpenPortsCollector(),
        ASNCollector(),
        ThreatIntelCollector(),
        HashIntelCollector(),
        CertificateFingerprintCollector(),
        VulnerabilityEnrichmentCollector(),
        EmailDNSCollector(),
        EmailBreachCollector(),
        EmailPlatformsCollector(),
        UniversalBreachCollector(),
        UsernamePlatformsCollector(),
        UsernameConnectionsCollector(),
        SocialDeepExtractorCollector(),
        GitHubDeepCollector(),
        GoogleEcosystemCollector(),
        GoogleGaiaCollector(),
        GoogleSpiderDALCollector(),
        GoogleDrivePublicCollector(),
        DorksOSINTCollector(),
        PublicWebDiscoveryCollector(),
        SocialSearchCollector(),
        NameIdentityCollector(),
        OrganizationIntelCollector(),
        PhoneIntelCollector(),
        CryptoBlockchainCollector(),
        AppStoreCollector(),
        ImageOSINTCollector(),
    )
}


def collectors_for(target_type: str) -> list[Collector]:
    return [collector for collector in COLLECTORS.values() if target_type in collector.supported_types]


def public_module_catalog() -> list[dict]:
    return [collector.metadata() for collector in COLLECTORS.values()]
