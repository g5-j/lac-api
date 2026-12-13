# LAC server-list and discovery analysis

Generated: 2026-12-13
Source: `analysis/latest/dump.cs` from the successful Metadata v39 IL2CPP dump.

## Confirmed findings

### 1. Public server browser is HTTP-backed

The game contains `ServerListAccess : MonoBehaviour` (TypeDefIndex 3422). Its serialized/public fields are:

- `getServerURL`
- `createServerURL`
- `deleteServerURL`
- `ips`

Its methods are:

- `GetServerList()` — RVA `0x16B5F24`
- `GetServers()` — coroutine, RVA `0x16B5F58`
- `GetPublicIP()` — coroutine, RVA `0x16B5C70`
- `SetServers(address, description, password, image)` — coroutine, RVA `0x16B5E9C`
- `ShareServer()` — RVA `0x16B5CF8`
- `ConnectRandomIP()` — RVA `0x16B5FE0`

The generated coroutine state-machine types confirm that `GetServers` and `SetServers` use Unity's legacy `WWW` request object. This is the primary public server-browser path to investigate. The endpoint values are serialized into Unity scene/prefab data; they are not exposed as constants in the IL2CPP type declaration.

### 2. Server-list heartbeat / advertisement URL

A separate class, `PlayerKillFeed`, defines:

- `SERVER_LIST_LINK = "https://lacrimesonline.com/laservers/ServerData.php"`
- `SERVER_LIST_INTERVAL = 3`
- `SERVER_LIST_TIMEOUT = 4`
- `SERVER_LIST_EXPIRE = 9`
- `SERVER_LIST_MAX_RETRY = 30`
- `SERVER_LIST_WATCHDOG = 30`

It also has `StartServerListLoop`, `ServerListLoop`, and `ServerListReply`.

This URL is confirmed in the binary, but it belongs to the in-game server-list heartbeat/advertisement loop. Do not assume it is the browser's `getServerURL`: that is a distinct serialized field on `ServerListAccess`.

Prior direct HTTP observation for `/laservers/ServerData.php` returned status 200 with an empty response body. Therefore, the endpoint's existence is confirmed, but a usable server-list response format is not.

### 3. LAN discovery is a separate mechanism

The game also contains Mirror discovery types:

- `DiscoveryRequest` (empty message)
- `DiscoveryResponse`: `matchPort`, `mapName`, `version`, `curPlayers`, `maxPlayers`
- `CustomNetworkDiscovery : NetworkDiscoveryBase<DiscoveryRequest, DiscoveryResponse>`
- `MenuLanDiscovery.StartDiscovery()`
- `MenuLanDiscovery.OnDiscoveredServer(response, endpoint)`

This is LAN/broadcast discovery and is not evidence of a global public server directory. Keep it separate from `ServerListAccess`.

## Data model confirmed for server entries

`ServerListObject` contains:

- `serverIp`
- `serverPort`
- `serverPassword`
- `serverTitle`
- `serverImage`
- `pingTxt`

This identifies the fields the UI consumes for each server card. It does not prove the exact JSON or text response schema.

## Next analysis target

The missing values are the serialized scene/prefab values assigned to `ServerListAccess.getServerURL`, `createServerURL`, and `deleteServerURL`.

Inspect the XAPK's OBB and Unity serialized assets for the `ServerListAccess` MonoBehaviour instance and resolve its referenced strings. The relevant asset data must be read from the actual package; do not infer endpoint paths from class names or fabricate routes.

Then inspect the `GetServers` coroutine implementation / request construction to establish HTTP method, query or form fields, response parsing, and error handling. The current IL2CPP dump provides method signatures and RVAs, not decompiled method bodies.

## Current conclusion

- Confirmed: the public browser uses a `ServerListAccess` component and `WWW` requests.
- Confirmed: a separate heartbeat URL is `https://lacrimesonline.com/laservers/ServerData.php`.
- Confirmed: LAN discovery uses Mirror UDP/broadcast discovery messages.
- Not yet confirmed: the browser's actual `getServerURL` value, its response schema, or a public endpoint suitable for the Discord monitor.
