import json
from urllib.parse import quote
from app.collectors.base import Collector, CollectionResult, entity, evidence
from app.collectors.safe_http import SafeFetchError, safe_http_get, safe_http_post_json
from app.services.targets import detect_crypto_network


class CryptoBlockchainCollector(Collector):
    module_id = "crypto.blockchain"
    name = "Cryptocurrency wallet & transaction graph"
    description = "Inspects public Bitcoin, Ethereum, Litecoin, Dogecoin and Solana wallet balances, token holdings and counterparty transactions."
    supported_types = ("crypto",)

    def collect(self, target: str) -> CollectionResult:
        result = CollectionResult()
        network = detect_crypto_network(target)
        if not network:
            raise ValueError("Unsupported cryptocurrency address format.")

        summary: dict = {"address": target, "network": network, "explorers": {}}
        source_url = ""

        if network == "bitcoin":
            addr_url = f"https://mempool.space/api/address/{quote(target)}"
            txs_url = f"https://mempool.space/api/address/{quote(target)}/txs"
            source_url = f"https://mempool.space/address/{quote(target)}"
            summary["explorers"] = {
                "mempool": source_url,
                "blockchair": f"https://blockchair.com/bitcoin/address/{quote(target)}",
            }
            st, _, body = safe_http_get(addr_url, {"Accept": "application/json"})
            if st != 200:
                result.warnings.append(f"Bitcoin mempool API returned HTTP {st}.")
                return result
            data = json.loads(body.decode("utf-8", errors="replace"))
            chain = data.get("chain_stats") or {}
            funded = int(chain.get("funded_txo_sum") or 0)
            spent = int(chain.get("spent_txo_sum") or 0)
            balance_btc = (funded - spent) / 1e8
            summary.update({
                "balance_btc": round(balance_btc, 8),
                "total_received_btc": round(funded / 1e8, 8),
                "total_sent_btc": round(spent / 1e8, 8),
                "tx_count": int(chain.get("tx_count") or 0),
            })

            # Counterparty wallet extraction from recent transactions
            counterparties: set[str] = set()
            try:
                st_tx, _, body_tx = safe_http_get(txs_url, {"Accept": "application/json"}, max_bytes=2_500_000)
                if st_tx == 200:
                    txs = json.loads(body_tx.decode("utf-8", errors="replace"))
                    for tx in txs[:10]:
                        for vin in tx.get("vin") or []:
                            addr = (vin.get("prevout") or {}).get("scriptpubkey_address")
                            if addr and addr != target:
                                counterparties.add(addr)
                        for vout in tx.get("vout") or []:
                            addr = vout.get("scriptpubkey_address")
                            if addr and addr != target:
                                counterparties.add(addr)
                        if len(counterparties) >= 12:
                            break
            except (SafeFetchError, json.JSONDecodeError):
                pass
            summary["counterparties"] = sorted(counterparties)[:12]
            for cp in summary["counterparties"]:
                result.entities.append(entity("crypto", cp, "Bitcoin counterparty wallet", {"network": "bitcoin"}, 0.88))
                result.relationships.append({
                    "source": target,
                    "target": cp,
                    "type": "transacted_with",
                    "explanation": "Public Bitcoin ledger records a transaction involving both this address and the counterparty wallet.",
                    "confidence": 0.88,
                })

        elif network == "ethereum":
            api_url = f"https://api.ethplorer.io/getAddressInfo/{quote(target)}?apiKey=freekey"
            source_url = f"https://etherscan.io/address/{quote(target)}"
            summary["explorers"] = {
                "etherscan": source_url,
                "blockchair": f"https://blockchair.com/ethereum/address/{quote(target)}",
            }
            st, _, body = safe_http_get(api_url, {"Accept": "application/json"})
            if st != 200:
                result.warnings.append(f"Ethereum explorer API returned HTTP {st}.")
                return result
            data = json.loads(body.decode("utf-8", errors="replace"))
            eth_info = data.get("ETH") or {}
            tokens = []
            for tok in (data.get("tokens") or [])[:15]:
                tinfo = tok.get("tokenInfo") or {}
                sym = tinfo.get("symbol") or tinfo.get("name")
                if sym:
                    tokens.append({"symbol": sym, "name": tinfo.get("name"), "contract": tinfo.get("address")})
                    result.entities.append(entity("technology", f"ERC20:{sym}", f"Token holding ({sym})", tinfo, 0.9))
                    result.relationships.append({
                        "source": target,
                        "target": f"ERC20:{sym}",
                        "type": "holds_token",
                        "explanation": f"Ethereum ledger records {sym} ERC-20 token activity on this address.",
                        "confidence": 0.9,
                    })
            summary.update({
                "balance_eth": eth_info.get("balance"),
                "total_in_eth": eth_info.get("totalIn"),
                "total_out_eth": eth_info.get("totalOut"),
                "tx_count": data.get("countTxs"),
                "is_contract": bool(data.get("contractInfo")),
                "tokens": tokens,
            })

        elif network in {"litecoin", "dogecoin"}:
            coin_code = "ltc" if network == "litecoin" else "doge"
            api_url = f"https://api.blockcypher.com/v1/{coin_code}/main/addrs/{quote(target)}/balance"
            source_url = f"https://blockchair.com/{network}/address/{quote(target)}"
            summary["explorers"] = {"blockchair": source_url}
            st, _, body = safe_http_get(api_url, {"Accept": "application/json"})
            if st != 200:
                result.warnings.append(f"{network.title()} API returned HTTP {st}.")
                return result
            data = json.loads(body.decode("utf-8", errors="replace"))
            summary.update({
                "balance": round(int(data.get("final_balance") or 0) / 1e8, 8),
                "total_received": round(int(data.get("total_received") or 0) / 1e8, 8),
                "total_sent": round(int(data.get("total_sent") or 0) / 1e8, 8),
                "tx_count": int(data.get("final_n_tx") or 0),
            })

        elif network == "solana":
            source_url = f"https://solscan.io/account/{quote(target)}"
            summary["explorers"] = {"solscan": source_url}
            status, _, body = safe_http_post_json(
                "https://api.mainnet-beta.solana.com",
                {"jsonrpc": "2.0", "id": 1, "method": "getBalance", "params": [target]},
                allowed_hosts=("api.mainnet-beta.solana.com",),
                headers={"User-Agent": "ARGUS-OSINT/0.4"},
                max_bytes=250_000,
            )
            if status != 200:
                result.warnings.append(f"Solana RPC returned HTTP {status}.")
                return result
            rpc_data = json.loads(body.decode("utf-8", errors="replace"))
            lamports = ((rpc_data.get("result") or {}).get("value")) or 0
            summary["balance_sol"] = round(int(lamports) / 1e9, 9)

        result.entities.append(entity("crypto", target, f"{network.title()} Wallet", summary, 1.0))
        result.evidence.append(evidence(self.module_id, f"{network.title()} public blockchain", source_url, summary, 0.96))
        return result
