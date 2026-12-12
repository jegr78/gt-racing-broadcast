# Changelog

## [2.0.0](https://github.com/jegr78/gt-racing-broadcast/compare/v1.15.0...v2.0.0) (2026-12-12)


### Features

* **cockpit:** Race Control desk frame with the live timing as the main area ([#1315](https://github.com/jegr78/gt-racing-broadcast/issues/1315)) ([ab23799](https://github.com/jegr78/gt-racing-broadcast/commit/ab2379993beb8cddede6bcc13287c5407e184733))
* **console, relay:** Race Control sets the HUD message, and Formation Lap and Final Lap follow the race ([#1389](https://github.com/jegr78/gt-racing-broadcast/issues/1389)) ([ee26e97](https://github.com/jegr78/gt-racing-broadcast/commit/ee26e97fe4b848cf04d0f1be9993a14206c9b148))
* **console:** approve all waiting driver requests on both desks ([#1336](https://github.com/jegr78/gt-racing-broadcast/issues/1336)) ([b38834e](https://github.com/jegr78/gt-racing-broadcast/commit/b38834e68fae08d40c76df0e0b12c93dd48d149b)), closes [#1327](https://github.com/jegr78/gt-racing-broadcast/issues/1327)
* **console:** the driver sign-up page lists the segments of the event mode and shows one sender command for the chosen platform ([#1358](https://github.com/jegr78/gt-racing-broadcast/issues/1358)) ([1dde926](https://github.com/jegr78/gt-racing-broadcast/commit/1dde92619618f8d1b917a8dc1c247e0ce428cbd9))
* **console:** the track map on the Race Control desk and in the cockpit ([#1339](https://github.com/jegr78/gt-racing-broadcast/issues/1339)) ([b3ff9f4](https://github.com/jegr78/gt-racing-broadcast/commit/b3ff9f4ee9823c379c20ade894859ad0687c9234)), closes [#1329](https://github.com/jegr78/gt-racing-broadcast/issues/1329)
* **desk:** area navigation and an always visible live column on the Race Control desk, Race area on the panel ([#1272](https://github.com/jegr78/gt-racing-broadcast/issues/1272)) ([d2ca4eb](https://github.com/jegr78/gt-racing-broadcast/commit/d2ca4eb6b134659a816993b4206db54d03b81fa0))
* **desk:** Race Control confirms which teams advance to the next qualifying segment ([#1514](https://github.com/jegr78/gt-racing-broadcast/issues/1514)) ([#1529](https://github.com/jegr78/gt-racing-broadcast/issues/1529)) ([3dd2cdf](https://github.com/jegr78/gt-racing-broadcast/commit/3dd2cdf2c2b5d8859f0c0c015723550765c4e7ba))
* **docs:** a public sender setup page drivers use any day before the race ([#1458](https://github.com/jegr78/gt-racing-broadcast/issues/1458)) ([27ab1ee](https://github.com/jegr78/gt-racing-broadcast/commit/27ab1eecde1d04db1bab6388e12a900508ca1404))
* **event-sim:** --to-chapter, and a later --from-chapter moves the state's wall-clock stamps ([#1427](https://github.com/jegr78/gt-racing-broadcast/issues/1427)) ([#1541](https://github.com/jegr78/gt-racing-broadcast/issues/1541)) ([05416a8](https://github.com/jegr78/gt-racing-broadcast/commit/05416a8240ebf37b667b88a1743d77dbf0905606))
* **event-sim, timing:** overlapping stint lobbies, each car switches to its next driver at its box stop ([#1374](https://github.com/jegr78/gt-racing-broadcast/issues/1374)) ([74ef711](https://github.com/jegr78/gt-racing-broadcast/commit/74ef7116a685a33185acba5122f9c55afdeaf788))
* **event-sim, tools:** film pacing, pages close, and the driver change stop follows the league's procedure ([#1375](https://github.com/jegr78/gt-racing-broadcast/issues/1375)) ([4cc62c7](https://github.com/jegr78/gt-racing-broadcast/commit/4cc62c7595710c6f0ab6baa088648669e990961c))
* **event-sim:** a CTC admin role that sets CTC up through its own pages ([#1464](https://github.com/jegr78/gt-racing-broadcast/issues/1464)) ([0c46b78](https://github.com/jegr78/gt-racing-broadcast/commit/0c46b787fd693456f28bdcb3742122565078ed3e))
* **event-sim:** a deck-moments scenario that shoots the race-day deck's remaining moments on the new race ([#1467](https://github.com/jegr78/gt-racing-broadcast/issues/1467)) ([df4f120](https://github.com/jegr78/gt-racing-broadcast/commit/df4f12041ad687f04cb534614d2f9385136933bb))
* **event-sim:** a Discord view role per stand-in member ([#1463](https://github.com/jegr78/gt-racing-broadcast/issues/1463)) ([a82cbc6](https://github.com/jegr78/gt-racing-broadcast/commit/a82cbc66ebcfdc58a89b54dbf6cb272fe14df390))
* **event-sim:** a record run saves each chapter's state and --from-chapter records on from it ([#1427](https://github.com/jegr78/gt-racing-broadcast/issues/1427)) ([#1539](https://github.com/jegr78/gt-racing-broadcast/issues/1539)) ([47748ef](https://github.com/jegr78/gt-racing-broadcast/commit/47748ef63a2e02f5339184b98436f834bb59dbbb))
* **event-sim:** a sprint lobby with twelve one-driver cars, qualifying and a held gap ([#1462](https://github.com/jegr78/gt-racing-broadcast/issues/1462)) ([268d70f](https://github.com/jegr78/gt-racing-broadcast/commit/268d70f4858fd837c87e21f637e83b4dad5bb42a))
* **event-sim:** build the missing CTC catalog seed before the run ([#1469](https://github.com/jegr78/gt-racing-broadcast/issues/1469)) ([e9f6489](https://github.com/jegr78/gt-racing-broadcast/commit/e9f648955f9b39ee51210f75b11c84db02dc0a3d))
* **event-sim:** bundled scenarios quick, multiclass, late-link, dc-rejoin, relay-crash, red-flag ([#1273](https://github.com/jegr78/gt-racing-broadcast/issues/1273)) ([1624290](https://github.com/jegr78/gt-racing-broadcast/commit/16242902188851fb42eea0b7ab55b23abf4371a9))
* **event-sim:** check every number across CTC, racecast and Discord ([#1477](https://github.com/jegr78/gt-racing-broadcast/issues/1477)) ([a10b0fa](https://github.com/jegr78/gt-racing-broadcast/commit/a10b0fa94421c1d739177d40a629316d631a6076))
* **event-sim:** desk, director and driver page actions for the event video ([#1317](https://github.com/jegr78/gt-racing-broadcast/issues/1317)) ([34ce3a9](https://github.com/jegr78/gt-racing-broadcast/commit/34ce3a9e4c44cf3267caf827deef01dcf0a87f1c))
* **event-sim:** flake diagnostics, failure classes and a host memory start check ([#1284](https://github.com/jegr78/gt-racing-broadcast/issues/1284)) ([c643c5a](https://github.com/jegr78/gt-racing-broadcast/commit/c643c5aa1ca87e339ccb6ca1d3fe8e0f0f09df59))
* **event-sim:** full scenario, the deck's race day in real time over three stints ([#1278](https://github.com/jegr78/gt-racing-broadcast/issues/1278)) ([e1e6c05](https://github.com/jegr78/gt-racing-broadcast/commit/e1e6c0543acf804f2906b4cd1f387a8cb76b7940))
* **event-sim:** polish the CTC matchday film ([#1484](https://github.com/jegr78/gt-racing-broadcast/issues/1484)) ([5c62926](https://github.com/jegr78/gt-racing-broadcast/commit/5c6292650a4ed1d633c9d1edd3ee0620b64c2bca))
* **event-sim:** read CTC and the Discord stand-in in checks and keep pages on the machine ([#1465](https://github.com/jegr78/gt-racing-broadcast/issues/1465)) ([f835505](https://github.com/jegr78/gt-racing-broadcast/commit/f835505cd1efa94e6093d008505737bacae62816))
* **event-sim:** real track line, HUD data, team looks, demo graphics, card look and a broadcast chat stand-in ([#1342](https://github.com/jegr78/gt-racing-broadcast/issues/1342)) ([4266cb2](https://github.com/jegr78/gt-racing-broadcast/commit/4266cb2a8fa0e9bfec3bf9a73e1dc40a8dcda09d))
* **event-sim:** record mode for the event video, with page videos, timeline and a real OBS ([#1318](https://github.com/jegr78/gt-racing-broadcast/issues/1318)) ([987692f](https://github.com/jegr78/gt-racing-broadcast/commit/987692ff70fd328d314dbc19fd6ae10d46b8bfe5))
* **event-sim:** role drivers for producer, director, race control, commentators, viewers and drivers ([#1268](https://github.com/jegr78/gt-racing-broadcast/issues/1268)) ([bf6d5bf](https://github.com/jegr78/gt-racing-broadcast/commit/bf6d5bf0a2de5b3c33444d9011c4183a4f651355))
* **event-sim:** run a CTC simulation instance as the league service ([#1461](https://github.com/jegr78/gt-racing-broadcast/issues/1461)) ([fe96246](https://github.com/jegr78/gt-racing-broadcast/commit/fe9624623ca09d6b6ad7a293a694918a66330908))
* **event-sim:** scenario engine, report and smoke scenario ([#1260](https://github.com/jegr78/gt-racing-broadcast/issues/1260)) ([f08cc22](https://github.com/jegr78/gt-racing-broadcast/commit/f08cc22fa48efd80bb5055ea64e7634bae9d95ac))
* **event-sim:** simulated Sheet with its Apps Script webhook, and a Discord webhook sink ([#1243](https://github.com/jegr78/gt-racing-broadcast/issues/1243)) ([c8d9aa0](https://github.com/jegr78/gt-racing-broadcast/commit/c8d9aa047b3a3ccf6dc0f8c30f7560ed3db51096))
* **event-sim:** stateful simulated OBS for the event simulation ([#1239](https://github.com/jegr78/gt-racing-broadcast/issues/1239)) ([5b56dd4](https://github.com/jegr78/gt-racing-broadcast/commit/5b56dd4a9fbaf01fd8523f3660b68aa4be5eaa06))
* **event-sim:** take the race table during an estimate and both classes on the desk and in the cockpit ([#1493](https://github.com/jegr78/gt-racing-broadcast/issues/1493)) ([2dd3934](https://github.com/jegr78/gt-racing-broadcast/commit/2dd3934b8e66da6c69752cb5c1bdce70eaf8bf4c))
* **event-sim:** the CTC film shows CTC's overlay, look and stewards' ruling ([#1491](https://github.com/jegr78/gt-racing-broadcast/issues/1491)) ([556a07c](https://github.com/jegr78/gt-racing-broadcast/commit/556a07cdc5f7ca30da71359db40bcdac9266b0f1))
* **event-sim:** the CTC matchday scenario ([#1473](https://github.com/jegr78/gt-racing-broadcast/issues/1473)) ([eab1173](https://github.com/jegr78/gt-racing-broadcast/commit/eab11735ef58931a73aacb3064f9a0f738da7fcd))
* **event-sim:** the full race starts each stint on a mix of tyre compounds ([#1522](https://github.com/jegr78/gt-racing-broadcast/issues/1522)) ([3a54af8](https://github.com/jegr78/gt-racing-broadcast/commit/3a54af84756676381c6d5003b6bd4f4c00c30174))
* **event-sim:** the full scenario and the film qualify with Q1 and a Super Pole of 7 on Racing Soft ([#1516](https://github.com/jegr78/gt-racing-broadcast/issues/1516)) ([#1531](https://github.com/jegr78/gt-racing-broadcast/issues/1531)) ([1708acf](https://github.com/jegr78/gt-racing-broadcast/commit/1708acfc8b5bb1d972c3ce0c8dcf33bf7eb4ddb5))
* **event-sim:** the full scenario films Race Control's GO countdowns at the restart and the rejoin ([#1441](https://github.com/jegr78/gt-racing-broadcast/issues/1441)) ([f60758f](https://github.com/jegr78/gt-racing-broadcast/commit/f60758fe5120180c5ff4995f577819e4c8d1a0b0))
* **event-sim:** the full scenario gains the walkthrough steps, captions, chapters and focus ([#1319](https://github.com/jegr78/gt-racing-broadcast/issues/1319)) ([bec1b82](https://github.com/jegr78/gt-racing-broadcast/commit/bec1b82cc6f8137a444c4332fa400c4a9f6b16ef)), closes [#1311](https://github.com/jegr78/gt-racing-broadcast/issues/1311)
* **event-sim:** the full scenario holds the splitscreen and shows the race timer, the DC standings, compounds, crew chat and Approve all ([#1345](https://github.com/jegr78/gt-racing-broadcast/issues/1345)) ([b87b757](https://github.com/jegr78/gt-racing-broadcast/commit/b87b757173b41c544aaaf866cb7c065bb5464fd3))
* **event-sim:** the full scenario plays qualifying the day before and swaps on the leader's box entry ([#1359](https://github.com/jegr78/gt-racing-broadcast/issues/1359)) ([a2ff675](https://github.com/jegr78/gt-racing-broadcast/commit/a2ff675471059daa500aa6978b8b900cd3c7ce06))
* **event-sim:** the full scenario runs each stint lobby to its lap count and plans the restart after the red flag ([#1362](https://github.com/jegr78/gt-racing-broadcast/issues/1362)) ([e99eecb](https://github.com/jegr78/gt-racing-broadcast/commit/e99eecb318b811c53dd8d86f3ddbf60d27db22ef))
* **event-sim:** yt-dlp and streamlink stand-ins that serve labelled test streams ([#1247](https://github.com/jegr78/gt-racing-broadcast/issues/1247)) ([3485832](https://github.com/jegr78/gt-racing-broadcast/commit/34858327effd1ea208e9c705fbe2b2785076251b))
* **event:** a plain Start event continues an unstopped event and resumes its stint and Part ([#1224](https://github.com/jegr78/gt-racing-broadcast/issues/1224)) ([1ccc8ad](https://github.com/jegr78/gt-racing-broadcast/commit/1ccc8ad4f216775167a940615a5e6a8a5b69a5d1))
* **film:** check the pictures before the render: opacity checks on real OBS and a contact sheet ([#1429](https://github.com/jegr78/gt-racing-broadcast/issues/1429)) ([5dcd96a](https://github.com/jegr78/gt-racing-broadcast/commit/5dcd96a11669c722f6270e25714538e12b8edc60))
* **film:** render the film in chapter segments and render one chapter alone ([#1430](https://github.com/jegr78/gt-racing-broadcast/issues/1430)) ([ae148cc](https://github.com/jegr78/gt-racing-broadcast/commit/ae148ccc691a0d10fe13339fec7e5633d23eddb1))
* **league:** ask the league service again until the result is stored with its graphic ([#1459](https://github.com/jegr78/gt-racing-broadcast/issues/1459)) ([3692dcd](https://github.com/jegr78/gt-racing-broadcast/commit/3692dcd467b06a1a1bfc9229a78216d8ab9b0fbf))
* **league:** export the race result to the league service ([#1296](https://github.com/jegr78/gt-racing-broadcast/issues/1296)) ([77415df](https://github.com/jegr78/gt-racing-broadcast/commit/77415dfd1016909bd4224555b6a39d142907f290))
* **league:** league graphics from CTC in the Sheet's slots, and the Director moves the leg ([#1494](https://github.com/jegr78/gt-racing-broadcast/issues/1494)) ([207b9a1](https://github.com/jegr78/gt-racing-broadcast/commit/207b9a19272c6a8ff57c3883bc1c53dd0db8e4e3))
* **league:** league service configuration, client and event loading ([#1292](https://github.com/jegr78/gt-racing-broadcast/issues/1292)) ([7bb5fb8](https://github.com/jegr78/gt-racing-broadcast/commit/7bb5fb895a43ffeeb9c4fd10d8aa4df990d94477))
* **league:** league widgets on the public timing page with the timing delay ([#1300](https://github.com/jegr78/gt-racing-broadcast/issues/1300)) ([307e550](https://github.com/jegr78/gt-racing-broadcast/commit/307e5504bc6026366d109549531cb29195f67b20))
* **league:** live state to the league service and league widgets the Director puts on air ([#1299](https://github.com/jegr78/gt-racing-broadcast/issues/1299)) ([fa85ff0](https://github.com/jegr78/gt-racing-broadcast/commit/fa85ff028652e64d58ff916176be3e92714de00c))
* **league:** the league service URL may be http:// or https://, the operator's choice ([#1425](https://github.com/jegr78/gt-racing-broadcast/issues/1425)) ([074b130](https://github.com/jegr78/gt-racing-broadcast/commit/074b130bd5702fe704d93e4ee55f2b31a7a769d3))
* **obs, console, cockpit:** the track map shows the cars in qualifying ([#1379](https://github.com/jegr78/gt-racing-broadcast/issues/1379)) ([8fae94c](https://github.com/jegr78/gt-racing-broadcast/commit/8fae94c1d44557c4138df4f4a3103dfeb08742be))
* **obs, console:** a car with a confirmed disconnect leaves the track map until it sends again ([#1388](https://github.com/jegr78/gt-racing-broadcast/issues/1388)) ([e4339a1](https://github.com/jegr78/gt-racing-broadcast/commit/e4339a11a4c35b5cfdc5b597154610e60c693498))
* **obs, event-sim:** a car leaves the track map once it has finished ([#1372](https://github.com/jegr78/gt-racing-broadcast/issues/1372)) ([39f9281](https://github.com/jegr78/gt-racing-broadcast/commit/39f92812f3d3d231c80c67cf6721b18b90a35b64))
* **obs:** the Director puts a full-screen live timing table on air, by itself at the race finish ([#1420](https://github.com/jegr78/gt-racing-broadcast/issues/1420)) ([04f7e7e](https://github.com/jegr78/gt-racing-broadcast/commit/04f7e7e343e3816045e35afd8edb1d86755887ea))
* **obs:** the overlay hides the track map during a red flag ([#1337](https://github.com/jegr78/gt-racing-broadcast/issues/1337)) ([7827e3b](https://github.com/jegr78/gt-racing-broadcast/commit/7827e3b359bc264f0dd1daf5f12eb8f757cbbc38)), closes [#1328](https://github.com/jegr78/gt-racing-broadcast/issues/1328)
* **obs:** the splitscreen hides the timing tower with the track map, NEXT brings both back ([#1455](https://github.com/jegr78/gt-racing-broadcast/issues/1455)) ([3b38adb](https://github.com/jegr78/gt-racing-broadcast/commit/3b38adbeeffa861ac211156f045fa1951578eb1d))
* **obs:** the splitscreen keeps the timing tower and the track map while the dashboard is on air ([#1371](https://github.com/jegr78/gt-racing-broadcast/issues/1371)) ([e3b2868](https://github.com/jegr78/gt-racing-broadcast/commit/e3b286843ccd78564602877de54ed86ac26211bf))
* **obs:** the splitscreen keeps the timing tower but hides the track map while the dashboard is on air ([#1387](https://github.com/jegr78/gt-racing-broadcast/issues/1387)) ([1b511a6](https://github.com/jegr78/gt-racing-broadcast/commit/1b511a6129e65f766b94f1ca22761c0dd0f7c7ae))
* **qualifying:** a segment plan in the Qualifying tab with groups, classes and advance rules ([#1512](https://github.com/jegr78/gt-racing-broadcast/issues/1512)) ([#1527](https://github.com/jegr78/gt-racing-broadcast/issues/1527)) ([0722216](https://github.com/jegr78/gt-racing-broadcast/commit/0722216b7e3829f8f90e796b3b9d2800293e305f))
* **qualifying:** knockout ranking and a grid from the segment plan ([#1513](https://github.com/jegr78/gt-racing-broadcast/issues/1513)) ([#1528](https://github.com/jegr78/gt-racing-broadcast/issues/1528)) ([7bdb014](https://github.com/jegr78/gt-racing-broadcast/commit/7bdb01484528025f766c334dd8cf62558ff7739a))
* **race, console:** a red flag is a lobby crash: positions only on air, no map, a red flag event, renamed restart rules ([#1400](https://github.com/jegr78/gt-racing-broadcast/issues/1400)) ([c269db9](https://github.com/jegr78/gt-racing-broadcast/commit/c269db9dbfefe78f2bdf6b1174d9124ad00b3c8c))
* **race:** a quiet sender's team goes on without a rejoin mark; the film follows the crew's review ([#1435](https://github.com/jegr78/gt-racing-broadcast/issues/1435)) ([3237c6f](https://github.com/jegr78/gt-racing-broadcast/commit/3237c6fb6092d0335d02acb800f9e5d2ffe47ef9))
* **race:** a self-contained race review file per event for stewards, after the relay stopped ([#1453](https://github.com/jegr78/gt-racing-broadcast/issues/1453)) ([e25e50d](https://github.com/jegr78/gt-racing-broadcast/commit/e25e50dd624cf09c6abe587010b30193893009df))
* **race:** count each team's tyre sets per compound for Race Control and the commentators ([#1483](https://github.com/jegr78/gt-racing-broadcast/issues/1483)) ([1bde62c](https://github.com/jegr78/gt-racing-broadcast/commit/1bde62cdf8b98c18eed3fb66c872f38d1b8abf52))
* **race:** live timing in the cockpit and a public delay of its own ([#1495](https://github.com/jegr78/gt-racing-broadcast/issues/1495)) ([82ae6f9](https://github.com/jegr78/gt-racing-broadcast/commit/82ae6f9a36a28e28915ad1b390148549052ab5e6))
* **race:** Race Control ends the race under a red flag with the frozen standings as the result ([#1448](https://github.com/jegr78/gt-racing-broadcast/issues/1448)) ([639466e](https://github.com/jegr78/gt-racing-broadcast/commit/639466e9f15fca03995980073b6051ef02db6caf))
* **race:** Race Control records a DC by hand, also for a car that runs on an estimate ([#1449](https://github.com/jegr78/gt-racing-broadcast/issues/1449)) ([405220b](https://github.com/jegr78/gt-racing-broadcast/commit/405220b2885a5c55cb759aa0b16f03ad7dec42e4))
* **race:** Race Control resolves the hiccups of a driver change at the desk ([#1451](https://github.com/jegr78/gt-racing-broadcast/issues/1451)) ([3064a24](https://github.com/jegr78/gt-racing-broadcast/commit/3064a24c544abc86dd53e4228153048207b06a5f))
* **race:** Race Control restarts a red flag in the next stint ([#1447](https://github.com/jegr78/gt-racing-broadcast/issues/1447)) ([bd332f0](https://github.com/jegr78/gt-racing-broadcast/commit/bd332f05ddb0e3a68554fc0e3f5fc1ebcbde5917))
* **race:** Race Control restarts after a red flag with a restart point, a hand-sorted grid and the crash question ([#1417](https://github.com/jegr78/gt-racing-broadcast/issues/1417)) ([f46115b](https://github.com/jegr78/gt-racing-broadcast/commit/f46115bd7170358d168baa767b95adc49e806764))
* **race:** Race Control's GO countdowns for a staggered restart and a rejoin ([#1437](https://github.com/jegr78/gt-racing-broadcast/issues/1437)) ([39e0d91](https://github.com/jegr78/gt-racing-broadcast/commit/39e0d915afd51a27d842ab6ac7d781c73ba8fb69))
* **race:** the desk shows the league broadcast's latency beside the public delay ([#1456](https://github.com/jegr78/gt-racing-broadcast/issues/1456)) ([#1537](https://github.com/jegr78/gt-racing-broadcast/issues/1537)) ([d93fac3](https://github.com/jegr78/gt-racing-broadcast/commit/d93fac3588402868786b629179b4d5cb7d4c9264))
* **race:** the Director syncs the tower on a car crossing the line in the program ([#1456](https://github.com/jegr78/gt-racing-broadcast/issues/1456)) ([#1536](https://github.com/jegr78/gt-racing-broadcast/issues/1536)) ([f5918df](https://github.com/jegr78/gt-racing-broadcast/commit/f5918df7e59ded6d57007bce313056d0776864ba))
* **race:** the timing tower follows the on-air feed's offset and glides on a feed change ([#1456](https://github.com/jegr78/gt-racing-broadcast/issues/1456)) ([#1532](https://github.com/jegr78/gt-racing-broadcast/issues/1532)) ([c5faddd](https://github.com/jegr78/gt-racing-broadcast/commit/c5faddd38a3912e494342bc3b2304f403cbed8f6))
* **relay, console:** lap counts per class for every stint lobby ([#1385](https://github.com/jegr78/gt-racing-broadcast/issues/1385)) ([d186eb3](https://github.com/jegr78/gt-racing-broadcast/commit/d186eb3a5256ac6c9f92b0528708a5d4631a40b7))
* **relay, console:** lap counts per stint lobby on the desk and a restart plan after a red flag ([#1355](https://github.com/jegr78/gt-racing-broadcast/issues/1355)) ([a790ee1](https://github.com/jegr78/gt-racing-broadcast/commit/a790ee1408e4987d5c4d9962264b8c3f3e8d1362))
* **relay, ui:** auto-arm is the producer's default for the A/B feeds ([#1335](https://github.com/jegr78/gt-racing-broadcast/issues/1335)) ([2a67b18](https://github.com/jegr78/gt-racing-broadcast/commit/2a67b18c71ec8e51759ae394b001ebb047dd38ea)), closes [#1325](https://github.com/jegr78/gt-racing-broadcast/issues/1325)
* **relay:** a solo event switches to qualifying mode and back ([#1460](https://github.com/jegr78/gt-racing-broadcast/issues/1460)) ([148e1ae](https://github.com/jegr78/gt-racing-broadcast/commit/148e1ae3c6a5b7e44c1526d19974b9d520a2c76d))
* **relay:** estimate each feed's offset from its HLS playlist time ([#1500](https://github.com/jegr78/gt-racing-broadcast/issues/1500)) ([4a36955](https://github.com/jegr78/gt-racing-broadcast/commit/4a36955fdfd5da64cc062c9d99eb448e30e60de7))
* **relay:** keep the producer PC from idle sleep while the relay runs ([#1117](https://github.com/jegr78/gt-racing-broadcast/issues/1117)) ([8dab9b9](https://github.com/jegr78/gt-racing-broadcast/commit/8dab9b9c9ed2260b8b2dafdbb860a9ffe90462cd))
* **relay:** Race start arms the race timer's automatic start ([#1334](https://github.com/jegr78/gt-racing-broadcast/issues/1334)) ([47a49e0](https://github.com/jegr78/gt-racing-broadcast/commit/47a49e01492c2cf4074b7c0122b9aaec3d6e49e9)), closes [#1324](https://github.com/jegr78/gt-racing-broadcast/issues/1324)
* **sender:** a full-screen terminal dashboard with --tui, also for a single iPhone ([#1403](https://github.com/jegr78/gt-racing-broadcast/issues/1403)) ([d834fa0](https://github.com/jegr78/gt-racing-broadcast/commit/d834fa09c0aa6127339b034cc2b6a1afbf611e85))
* **sender:** a local browser dashboard of the driver's own GT7 telemetry ([#1401](https://github.com/jegr78/gt-racing-broadcast/issues/1401)) ([b3057fd](https://github.com/jegr78/gt-racing-broadcast/commit/b3057fd11cf835ac8fabab9fb21dda1c88e6bf69))
* **sender:** a second start hands over to a running practice sender; --stop and --replace ([#1547](https://github.com/jegr78/gt-racing-broadcast/issues/1547)) ([28b9fb2](https://github.com/jegr78/gt-racing-broadcast/commit/28b9fb2e7c7f667e099484aaca94e4524fbe7bac))
* **sender:** forward the GT7 packets to several apps at once ([#1391](https://github.com/jegr78/gt-racing-broadcast/issues/1391)) ([40b09c2](https://github.com/jegr78/gt-racing-broadcast/commit/40b09c2dcda14921101093ea8e69ae12418edf83))
* **sender:** join an event from the dashboard's settings without a restart ([#1457](https://github.com/jegr78/gt-racing-broadcast/issues/1457)) ([d910a47](https://github.com/jegr78/gt-racing-broadcast/commit/d910a47caada60a679c8e0d3fd756bea6a11ac32))
* **sender:** one command, status, log and settings in the dashboard, plain terminal lines ([#1413](https://github.com/jegr78/gt-racing-broadcast/issues/1413)) ([5b3b8cf](https://github.com/jegr78/gt-racing-broadcast/commit/5b3b8cf0204e88e9578b334d52351fa8df0df59f))
* **sender:** the sender finds the PlayStation without a broadcast, also on an iPhone ([#1357](https://github.com/jegr78/gt-racing-broadcast/issues/1357)) ([c40d507](https://github.com/jegr78/gt-racing-broadcast/commit/c40d5079c8f76376dd8d6c2b61ba9a83cf3b45f6))
* **simulation:** simulation mode for rehearsing an event without real parties ([#1238](https://github.com/jegr78/gt-racing-broadcast/issues/1238)) ([24cbaa5](https://github.com/jegr78/gt-racing-broadcast/commit/24cbaa5c3066451f0c4734313fc579d23c015c47))
* **telemetry:** dashboard controls in both desks, qualifying corrections and a 15-car driver replay ([#1115](https://github.com/jegr78/gt-racing-broadcast/issues/1115)) ([#1146](https://github.com/jegr78/gt-racing-broadcast/issues/1146)) ([f0a0656](https://github.com/jegr78/gt-racing-broadcast/commit/f0a0656f506e85eec402cfea9a5ca686da2b9c57))
* **telemetry:** driver dashboard data with delay, fastest lap, qualifying ranking and the Cup Team column ([#1115](https://github.com/jegr78/gt-racing-broadcast/issues/1115)) ([#1144](https://github.com/jegr78/gt-racing-broadcast/issues/1144)) ([bebaeab](https://github.com/jegr78/gt-racing-broadcast/commit/bebaeab94c8fa015e469d85699eaa224c178ec7f))
* **telemetry:** driver dashboard overlay for OBS and the cockpit timing card ([#1115](https://github.com/jegr78/gt-racing-broadcast/issues/1115)) ([#1145](https://github.com/jegr78/gt-racing-broadcast/issues/1145)) ([ab43c4a](https://github.com/jegr78/gt-racing-broadcast/commit/ab43c4a669a7a8b13e6c337a3361def56c52dfc7))
* **telemetry:** driver telemetry controls in the Race Control desk and the Director Panel ([#1114](https://github.com/jegr78/gt-racing-broadcast/issues/1114)) ([#1141](https://github.com/jegr78/gt-racing-broadcast/issues/1141)) ([b0d16ea](https://github.com/jegr78/gt-racing-broadcast/commit/b0d16eae25490d0b6d63c3e2b2f8514043639b9d))
* **telemetry:** driver telemetry invite link, ingest and sender ([#1111](https://github.com/jegr78/gt-racing-broadcast/issues/1111)) ([#1137](https://github.com/jegr78/gt-racing-broadcast/issues/1137)) ([e2e92be](https://github.com/jegr78/gt-racing-broadcast/commit/e2e92be5f78e7077b5c16642735f19ba6bc1f874))
* **telemetry:** driver telemetry probe: sender, relay ingest, simulated PS5 and load tool ([#1110](https://github.com/jegr78/gt-racing-broadcast/issues/1110)) ([#1134](https://github.com/jegr78/gt-racing-broadcast/issues/1134)) ([a41dca2](https://github.com/jegr78/gt-racing-broadcast/commit/a41dca23db04f692c26bb7ca3262c52b86448f91))
* **telemetry:** forward GT7 packets from the relay to other telemetry apps ([#1130](https://github.com/jegr78/gt-racing-broadcast/issues/1130)) ([#1135](https://github.com/jegr78/gt-racing-broadcast/issues/1135)) ([adb8c27](https://github.com/jegr78/gt-racing-broadcast/commit/adb8c27cf4fbac280b94ddd2335b7e43d2b6c47d))
* **telemetry:** measure wheelspin and lock-ups from wheel rotation and tyre radius ([#1121](https://github.com/jegr78/gt-racing-broadcast/issues/1121)) ([11640d0](https://github.com/jegr78/gt-racing-broadcast/commit/11640d09b6753eb6b55f0aefe0353e317042f469))
* **telemetry:** pick the GT7 track layout before the event ([#1132](https://github.com/jegr78/gt-racing-broadcast/issues/1132)) ([3cbbaee](https://github.com/jegr78/gt-racing-broadcast/commit/3cbbaee4738dc9a0714a672a842b488541d98b97))
* **telemetry:** probe stage 2 kit, sender self-check and lobby test runbook ([#1290](https://github.com/jegr78/gt-racing-broadcast/issues/1290)) ([abb6947](https://github.com/jegr78/gt-racing-broadcast/commit/abb6947ec878215abb24f98f993366d29fe749f7))
* **telemetry:** public live timing page behind a per-event link ([#1128](https://github.com/jegr78/gt-racing-broadcast/issues/1128)) ([#1148](https://github.com/jegr78/gt-racing-broadcast/issues/1148)) ([64de60b](https://github.com/jegr78/gt-racing-broadcast/commit/64de60baecc6d5c87a7b88adbbc909890d0f93b5))
* **telemetry:** race distance, driver changes and gaps from driver telemetry ([#1112](https://github.com/jegr78/gt-racing-broadcast/issues/1112)) ([#1138](https://github.com/jegr78/gt-racing-broadcast/issues/1138)) ([6619a0f](https://github.com/jegr78/gt-racing-broadcast/commit/6619a0f64951692633d3d6552d91c9cceb1b85ed))
* **telemetry:** red flag restart, rejoin, corrections and change overrides ([#1113](https://github.com/jegr78/gt-racing-broadcast/issues/1113)) ([#1140](https://github.com/jegr78/gt-racing-broadcast/issues/1140)) ([1710ad9](https://github.com/jegr78/gt-racing-broadcast/commit/1710ad901cb3d87462e50e61c62462734bf580ce))
* **telemetry:** report GT7 packet loss and decode failures ([#1120](https://github.com/jegr78/gt-racing-broadcast/issues/1120)) ([a9d6d6d](https://github.com/jegr78/gt-racing-broadcast/commit/a9d6d6d464f01c0cdfa0e71c4c9f534dc400a0f5))
* **telemetry:** tyre compound per entry and display switches for compound and fuel ([#1123](https://github.com/jegr78/gt-racing-broadcast/issues/1123)) ([#1147](https://github.com/jegr78/gt-racing-broadcast/issues/1147)) ([5667b87](https://github.com/jegr78/gt-racing-broadcast/commit/5667b878c79d4c004abd825c8e889093da208b7a))
* **timing:** a confirmed disconnect reads DC on every screen ([#1175](https://github.com/jegr78/gt-racing-broadcast/issues/1175)) ([5382d41](https://github.com/jegr78/gt-racing-broadcast/commit/5382d410298ff9db5f286088d33c2316cf67ebe1))
* **timing:** a driver change at a stint switch counts as a pit stop ([#1215](https://github.com/jegr78/gt-racing-broadcast/issues/1215)) ([a6cac09](https://github.com/jegr78/gt-racing-broadcast/commit/a6cac094c020813d38880b705dff123482a920e1))
* **timing:** an estimate can place a quiet car ahead of its reference ([#1206](https://github.com/jegr78/gt-racing-broadcast/issues/1206)) ([2e4988c](https://github.com/jegr78/gt-racing-broadcast/commit/2e4988cb85a433d970a650c3ebd1580992e0d497))
* **timing:** an estimated car moves on the track map, in a dashed amber ring ([#1182](https://github.com/jegr78/gt-racing-broadcast/issues/1182)) ([8bff018](https://github.com/jegr78/gt-racing-broadcast/commit/8bff01894ebccd5376c94f111f8d719a952755be))
* **timing:** brand logos on the tower, the desks, the cockpit and public timing ([#1192](https://github.com/jegr78/gt-racing-broadcast/issues/1192)) ([57e86d9](https://github.com/jegr78/gt-racing-broadcast/commit/57e86d9491df52bd178f140f76ed58c9aafae423))
* **timing:** entries without a sender, retirement (DNF) and driver name overrides ([#1195](https://github.com/jegr78/gt-racing-broadcast/issues/1195)) ([77638ab](https://github.com/jegr78/gt-racing-broadcast/commit/77638abf221cfed386e97f42290a0d7ddedced0a))
* **timing:** estimated position for a car without data (EST) ([#1176](https://github.com/jegr78/gt-racing-broadcast/issues/1176)) ([434af34](https://github.com/jegr78/gt-racing-broadcast/commit/434af344c577956908965c1ba949cf6c75338cca))
* **timing:** exact gaps for cars far behind, over the whole race ([#1174](https://github.com/jegr78/gt-racing-broadcast/issues/1174)) ([faffc89](https://github.com/jegr78/gt-racing-broadcast/commit/faffc897dffae392298f544795e0568a3e827f67))
* **timing:** fuel column and chequered flag on the timing tower ([#1184](https://github.com/jegr78/gt-racing-broadcast/issues/1184)) ([b8e7057](https://github.com/jegr78/gt-racing-broadcast/commit/b8e705784357f60620286d7f68617023bb8ec2b6))
* **timing:** multiclass events, ranked and shown per class ([#1197](https://github.com/jegr78/gt-racing-broadcast/issues/1197)) ([5a6446d](https://github.com/jegr78/gt-racing-broadcast/commit/5a6446d8497f7b7cde86a1e3ecf2c3a9bd898753))
* **timing:** optional Cloudflare fan-out for the public live timing page ([#1161](https://github.com/jegr78/gt-racing-broadcast/issues/1161)) ([#1162](https://github.com/jegr78/gt-racing-broadcast/issues/1162)) ([170665f](https://github.com/jegr78/gt-racing-broadcast/commit/170665fd76827addb17276faf44b5a73638dd7c0))
* **timing:** qualifying result pages in the live timing at the end of qualifying ([#1515](https://github.com/jegr78/gt-racing-broadcast/issues/1515)) ([#1530](https://github.com/jegr78/gt-racing-broadcast/issues/1530)) ([2bef241](https://github.com/jegr78/gt-racing-broadcast/commit/2bef2413d20a484cf74ba48bb0770fecb8d8325b))
* **timing:** qualifying shows best lap, gap to P1, interval and last lap per class ([#1216](https://github.com/jegr78/gt-racing-broadcast/issues/1216)) ([5bd6dc3](https://github.com/jegr78/gt-racing-broadcast/commit/5bd6dc331ee23b4e545689524ee4c8de38b7881a))
* **timing:** Race Control adds a qualifying lap for any entry, with or without a sender ([#1225](https://github.com/jegr78/gt-racing-broadcast/issues/1225)) ([2f380d2](https://github.com/jegr78/gt-racing-broadcast/commit/2f380d2586101e030bcabc776d28beb4d669ef5a))
* **timing:** Race Control approves each driver before the relay uses its telemetry ([#1210](https://github.com/jegr78/gt-racing-broadcast/issues/1210)) ([e031a85](https://github.com/jegr78/gt-racing-broadcast/commit/e031a85e34acae48378e1bad96ae0bdb88f7516e))
* **timing:** race recording, DC events and the leader gap ([#1167](https://github.com/jegr78/gt-racing-broadcast/issues/1167)) ([1974fd7](https://github.com/jegr78/gt-racing-broadcast/commit/1974fd745e179d340a1cf980faab3fff1104c8d6))
* **timing:** the lap header counts race laps; the crew also sees GT7's lobby lap ([#1214](https://github.com/jegr78/gt-racing-broadcast/issues/1214)) ([2d278b2](https://github.com/jegr78/gt-racing-broadcast/commit/2d278b22f1a29abcca744db2ac1a0e518a2fc393))
* **timing:** the public page keeps every column, a confirmed disconnect reads DC ([#1173](https://github.com/jegr78/gt-racing-broadcast/issues/1173)) ([91af930](https://github.com/jegr78/gt-racing-broadcast/commit/91af93049a940635ea9ce17f5880ca028d68b2c3))
* **timing:** the public timing page blanks a run-out race timer like the HUD ([#1338](https://github.com/jegr78/gt-racing-broadcast/issues/1338)) ([8284809](https://github.com/jegr78/gt-racing-broadcast/commit/8284809622832194a867f231afbda29298bdadf7)), closes [#1333](https://github.com/jegr78/gt-racing-broadcast/issues/1333)
* **timing:** the timing tower uses the free height of the page ([#1200](https://github.com/jegr78/gt-racing-broadcast/issues/1200)) ([4829998](https://github.com/jegr78/gt-racing-broadcast/commit/48299988d6cf7ee27512e8ced00be286fecbbb27))
* **timing:** the tower cycles gap, interval and last lap ([#1190](https://github.com/jegr78/gt-racing-broadcast/issues/1190)) ([f4b372d](https://github.com/jegr78/gt-racing-broadcast/commit/f4b372d6ef39843fb12aa46af2991d43ec64171a))
* **timing:** the tower flashes a car's new lap time instead of a last lap phase ([#1193](https://github.com/jegr78/gt-racing-broadcast/issues/1193)) ([b6269cb](https://github.com/jegr78/gt-racing-broadcast/commit/b6269cb7e1f6b3b16988bc03b7f9041ffcd473b9))
* **timing:** the tower header names the gap or interval column in a badge ([#1205](https://github.com/jegr78/gt-racing-broadcast/issues/1205)) ([7ff1523](https://github.com/jegr78/gt-racing-broadcast/commit/7ff15235e515a281b3a8ef2d5be20e3acf0d711d))
* **timing:** upload budget instead of a viewer cap for the public timing page ([#1128](https://github.com/jegr78/gt-racing-broadcast/issues/1128)) ([#1160](https://github.com/jegr78/gt-racing-broadcast/issues/1160)) ([a00f8c1](https://github.com/jegr78/gt-racing-broadcast/commit/a00f8c14d3ab64eb7c8ff2487b72450e946c7bea))
* **tools:** add a viewer load tool for the public timing page and the stage 1 probe runbook ([#1246](https://github.com/jegr78/gt-racing-broadcast/issues/1246)) ([61bd6e3](https://github.com/jegr78/gt-racing-broadcast/commit/61bd6e358cd551d34601529843e97a07ae4a8e0c))
* **tools:** one command for the CTC matchday simulation and its film ([#1482](https://github.com/jegr78/gt-racing-broadcast/issues/1482)) ([6f8e0e6](https://github.com/jegr78/gt-racing-broadcast/commit/6f8e0e65bc260e8ec4a38b3fb433957e9880f90b))
* **tools:** render the event walkthrough film from a recording ([#1321](https://github.com/jegr78/gt-racing-broadcast/issues/1321)) ([281821b](https://github.com/jegr78/gt-racing-broadcast/commit/281821bc5bedbad6f86a72bd3bd45bb06fe963db)), closes [#1312](https://github.com/jegr78/gt-racing-broadcast/issues/1312)
* **tools:** the walkthrough film opens and closes with title cards and marks qualifying and race day ([#1361](https://github.com/jegr78/gt-racing-broadcast/issues/1361)) ([4e2666c](https://github.com/jegr78/gt-racing-broadcast/commit/4e2666c705988fcb247df208b2b61971af2e6f0e))
* **tools:** the walkthrough film paces the opening, approvals and swaps and shows cockpits only while needed ([#1347](https://github.com/jegr78/gt-racing-broadcast/issues/1347)) ([575411b](https://github.com/jegr78/gt-racing-broadcast/commit/575411b0054450c5963d2a3032b43c9376239a82))
* **tools:** the walkthrough film plays several music tracks in turn with a crossfade ([#1363](https://github.com/jegr78/gt-racing-broadcast/issues/1363)) ([c1872a7](https://github.com/jegr78/gt-racing-broadcast/commit/c1872a79b5e91c341a71aa4bf33db1b930e25c41))


### Bug Fixes

* **ai:** a terminated job parent reaps its provider even when the signal hits Popen's lock ([#1297](https://github.com/jegr78/gt-racing-broadcast/issues/1297)) ([abd2d2e](https://github.com/jegr78/gt-racing-broadcast/commit/abd2d2ea8c63600399f457298c403ef5d9338a58))
* **ai:** a terminated parent ends its provider tree and probes get no league secrets ([#1153](https://github.com/jegr78/gt-racing-broadcast/issues/1153)) ([8818953](https://github.com/jegr78/gt-racing-broadcast/commit/88189534ff7aa5fb1460fe987e00d4a9d7068d37))
* **build:** freeze league_graphics into the racecast binary ([#1496](https://github.com/jegr78/gt-racing-broadcast/issues/1496)) ([d56baad](https://github.com/jegr78/gt-racing-broadcast/commit/d56baadc7bbb175e618fab3df48354fd3336719f))
* **ci:** build, release and test pipeline findings from the v1.5.0 review ([#1154](https://github.com/jegr78/gt-racing-broadcast/issues/1154)) ([23386d7](https://github.com/jegr78/gt-racing-broadcast/commit/23386d7a38e52a332e0cd72c48cc913a219a31fb))
* **ci:** ci-ok is green only when every needed job succeeded or was skipped ([#1497](https://github.com/jegr78/gt-racing-broadcast/issues/1497)) ([fdd64d2](https://github.com/jegr78/gt-racing-broadcast/commit/fdd64d2e213ca3a8dcd09bab7c9216bf8472675e))
* **ci:** import each module one way in the engine, no unused test value, and a lint guard for both ([#1279](https://github.com/jegr78/gt-racing-broadcast/issues/1279)) ([5b121d2](https://github.com/jegr78/gt-racing-broadcast/commit/5b121d208391b0a13cf649a4f443eda2413b5fb1))
* **cli:** drop an unused local in the race settings write (CodeQL py/unused-local-variable [#302](https://github.com/jegr78/gt-racing-broadcast/issues/302)) ([#1142](https://github.com/jegr78/gt-racing-broadcast/issues/1142)) ([14c67c8](https://github.com/jegr78/gt-racing-broadcast/commit/14c67c85eff80d525653ca260d0b4205f9885a88))
* **coach:** keep the references list when the final proof replaces the view ([#1242](https://github.com/jegr78/gt-racing-broadcast/issues/1242)) ([9c63aba](https://github.com/jegr78/gt-racing-broadcast/commit/9c63abab975e4e682c005a54fcd7ad423dc99df1))
* **cockpit:** the timing table shows tyres as rings, so the Sets column fits the card again ([#1492](https://github.com/jegr78/gt-racing-broadcast/issues/1492)) ([b8c7521](https://github.com/jegr78/gt-racing-broadcast/commit/b8c752145870eb02e7f0bf3176c3688b0b2dab07))
* **console:** Final lap takes one click ([#1350](https://github.com/jegr78/gt-racing-broadcast/issues/1350)) ([f476c37](https://github.com/jegr78/gt-racing-broadcast/commit/f476c378e12381f4920b2b346b4a20df9e39aa9a))
* **console:** the desks poll one round at a time and never freeze after a click ([#1505](https://github.com/jegr78/gt-racing-broadcast/issues/1505)) ([5c2105c](https://github.com/jegr78/gt-racing-broadcast/commit/5c2105c5ad5de992ba3947558bef0e2bee7640bf))
* **console:** the invite page's Android command keeps Termux awake ([#1474](https://github.com/jegr78/gt-racing-broadcast/issues/1474)) ([65a77df](https://github.com/jegr78/gt-racing-broadcast/commit/65a77df6891f0f61b47729baee3845668c65ddd3))
* Control Center, CI and docs findings from the 1.16 range review ([#1220](https://github.com/jegr78/gt-racing-broadcast/issues/1220)) ([f7be9a3](https://github.com/jegr78/gt-racing-broadcast/commit/f7be9a3e258b9dffa3ae7a19935283b1b371d51d))
* **desk:** review findings for the Race Control desk, the panel and repeated red flags ([#1283](https://github.com/jegr78/gt-racing-broadcast/issues/1283)) ([fae80ab](https://github.com/jegr78/gt-racing-broadcast/commit/fae80ab85cec482e749034381438e551ad10d1ef))
* **director:** a Part status asked for while the last Part ends no longer shows it live again ([#1431](https://github.com/jegr78/gt-racing-broadcast/issues/1431)) ([1874f71](https://github.com/jegr78/gt-racing-broadcast/commit/1874f71d1901e463e522409857e3ddc5154f4650))
* **director:** an older Part status answer no longer puts an ended Part back on LIVE ([#1424](https://github.com/jegr78/gt-racing-broadcast/issues/1424)) ([64bb5fd](https://github.com/jegr78/gt-racing-broadcast/commit/64bb5fde91a889029ff493961fb91df47c6e5ecf))
* **director:** LIVE TIMING moves beside POV so the live column fits 1440x900 again ([#1517](https://github.com/jegr78/gt-racing-broadcast/issues/1517)) ([0ecd160](https://github.com/jegr78/gt-racing-broadcast/commit/0ecd160f07e2b3249401292e860d9a0bacaab9bd))
* **driver-race:** count a lap for the fastest lap only when GT7 takes it as best lap ([#1289](https://github.com/jegr78/gt-racing-broadcast/issues/1289)) ([8200ff8](https://github.com/jegr78/gt-racing-broadcast/commit/8200ff8ac8b57243102e93fc43cc83edc0935f6f))
* **driver-race:** lap count and distance on a pit-lane finish line ([#1286](https://github.com/jegr78/gt-racing-broadcast/issues/1286)) ([08e3ede](https://github.com/jegr78/gt-racing-broadcast/commit/08e3ede4e9e1e0e7fbc5b470c7d0f29b826c2043))
* **e2e:** the league-service check keeps its relay, UI and feed ports distinct ([#1410](https://github.com/jegr78/gt-racing-broadcast/issues/1410)) ([ee2040e](https://github.com/jegr78/gt-racing-broadcast/commit/ee2040e45510addb0a20fffc6ddccb302f412eb7))
* **event-sim, event-video:** sender film captions wait for their state, and the tower never shows before its chapter ([#1414](https://github.com/jegr78/gt-racing-broadcast/issues/1414)) ([f645245](https://github.com/jegr78/gt-racing-broadcast/commit/f645245d45b7604c11cca6a3b98e57518bbecc82))
* **event-sim, tools:** the full scenario follows the broadcast lifecycle and the film shows no grey or covered views ([#1378](https://github.com/jegr78/gt-racing-broadcast/issues/1378)) ([58ddc1c](https://github.com/jegr78/gt-racing-broadcast/commit/58ddc1c16d1ee0aaf109846173e8e5d45f8ee87a))
* **event-sim:** a chapter restore shows the relay's on-air feed in a real OBS ([#1554](https://github.com/jegr78/gt-racing-broadcast/issues/1554)) ([c58c2a9](https://github.com/jegr78/gt-racing-broadcast/commit/c58c2a9157140817333c1019eda4f34ac2631f25))
* **event-sim:** a CTC run refuses Playwright traces ([#1485](https://github.com/jegr78/gt-racing-broadcast/issues/1485)) ([ace70cb](https://github.com/jegr78/gt-racing-broadcast/commit/ace70cb3716ab6f181daca1314f0a8f3d899f1f0))
* **event-sim:** a failure window under a second is never called host starved ([#1407](https://github.com/jegr78/gt-racing-broadcast/issues/1407)) ([98d9754](https://github.com/jegr78/gt-racing-broadcast/commit/98d9754d53f54d333f0673318023401dae93424d))
* **event-sim:** a mid-race chapter seam keeps the drivers' field, the race state and the on-air feed ([#1549](https://github.com/jegr78/gt-racing-broadcast/issues/1549)) ([381fe50](https://github.com/jegr78/gt-racing-broadcast/commit/381fe50b103c11bbc2e51b9f0658aaad0dc4ea89))
* **event-sim:** a rejoining car stands until a posted batch showed it, and a GO waiting for its reference is no zero ([#1489](https://github.com/jegr78/gt-racing-broadcast/issues/1489)) ([078d1c3](https://github.com/jegr78/gt-racing-broadcast/commit/078d1c31f6f1bd76e80a7f807116b9c430038bf0))
* **event-sim:** a stub lock file Windows is still deleting counts as held ([#1291](https://github.com/jegr78/gt-racing-broadcast/issues/1291)) ([a06779a](https://github.com/jegr78/gt-racing-broadcast/commit/a06779a086c7ee21e75dde783f97d478a45dc0bc))
* **event-sim:** a terminal page runs its command in a UTF-8 locale, so the sender TUI draws its box lines ([#1408](https://github.com/jegr78/gt-racing-broadcast/issues/1408)) ([cf05f76](https://github.com/jegr78/gt-racing-broadcast/commit/cf05f76c9934ab6a91007f66f37cc12cb3d47f81))
* **event-sim:** a view open at a chapter seam plays on until its page reopens ([#1427](https://github.com/jegr78/gt-racing-broadcast/issues/1427)) ([#1540](https://github.com/jegr78/gt-racing-broadcast/issues/1540)) ([61b6fe7](https://github.com/jegr78/gt-racing-broadcast/commit/61b6fe7087e6d1e232c6e7b389baeac3c88e3412))
* **event-sim:** close the CTC simulation's loose ends ([#1486](https://github.com/jegr78/gt-racing-broadcast/issues/1486)) ([bab8575](https://github.com/jegr78/gt-racing-broadcast/commit/bab85750ff9a9732bb2ac631547c267ea04861a3))
* **event-sim:** close the devnull handle after redirecting a broken stdout ([#1258](https://github.com/jegr78/gt-racing-broadcast/issues/1258)) ([3f1649e](https://github.com/jegr78/gt-racing-broadcast/commit/3f1649e4e16c4b8778043c1c5a15a2f8744d7fc2))
* **event-sim:** Ctrl+C reaches a terminal command also from a backgrounded run ([#1507](https://github.com/jegr78/gt-racing-broadcast/issues/1507)) ([8f5ca58](https://github.com/jegr78/gt-racing-broadcast/commit/8f5ca58b0b1a7e8eeb2ab1b205e36d5f9bf47ed3))
* **event-sim:** desk-fit no longer looks for a class lap row in the live column ([#1519](https://github.com/jegr78/gt-racing-broadcast/issues/1519)) ([3daeae8](https://github.com/jegr78/gt-racing-broadcast/commit/3daeae85b9eee5e5674944285f51d4a607f94220))
* **event-sim:** qualifying timer, Race Control messages, stint 1 sign-up and the chat widget in the full scenario ([#1373](https://github.com/jegr78/gt-racing-broadcast/issues/1373)) ([f7f6a84](https://github.com/jegr78/gt-racing-broadcast/commit/f7f6a8429864ca1e33e59e42b075f82128aabe1d))
* **event-sim:** quick waits for the public timing's delay before it reads the DC there ([#1509](https://github.com/jegr78/gt-racing-broadcast/issues/1509)) ([8b7ed53](https://github.com/jegr78/gt-racing-broadcast/commit/8b7ed5398dec6f137ca4dd173aef257bc432e428))
* **event-sim:** read-only relay checks, [event] validated at load, no wall-clock in obs-sim tests ([#1281](https://github.com/jegr78/gt-racing-broadcast/issues/1281)) ([c735a30](https://github.com/jegr78/gt-racing-broadcast/commit/c735a301b532dbba06c8b1601c4ca92f28dbd446))
* **event-sim:** shots that wait for their state, the multiclass cockpit and the wiki's full-page desks ([#1499](https://github.com/jegr78/gt-racing-broadcast/issues/1499)) ([a1cd153](https://github.com/jegr78/gt-racing-broadcast/commit/a1cd153afb26d018fece8ff950b4b37a31f35f88))
* **event-sim:** SIGTERM and SIGHUP stop a run like Ctrl+C ([#1343](https://github.com/jegr78/gt-racing-broadcast/issues/1343)) ([d0ce3b2](https://github.com/jegr78/gt-racing-broadcast/commit/d0ce3b2d3f9c4728318acfd99904ae6ec8319d27))
* **event-sim:** stop() lets a handler that started its answer finish it ([#1450](https://github.com/jegr78/gt-racing-broadcast/issues/1450)) ([972bc91](https://github.com/jegr78/gt-racing-broadcast/commit/972bc91a948ad701b5a87c89584d084e5ed82a4e))
* **event-sim:** the CTC matchday film shows the solo program a lap race needs ([#1488](https://github.com/jegr78/gt-racing-broadcast/issues/1488)) ([6df32fb](https://github.com/jegr78/gt-racing-broadcast/commit/6df32fba6ef17ada48965c7ecf8655d71915fe9f))
* **event-sim:** the CTC matchday's timing tower starts below CTC's match banner ([#1510](https://github.com/jegr78/gt-racing-broadcast/issues/1510)) ([0f8a784](https://github.com/jegr78/gt-racing-broadcast/commit/0f8a784a5593c6881f2ec2ab8ac9321cd7750dd6))
* **event-sim:** the film's restart lobby gives back the time the red flag cost ([#1478](https://github.com/jegr78/gt-racing-broadcast/issues/1478)) ([da84cc1](https://github.com/jegr78/gt-racing-broadcast/commit/da84cc12a1bb2efd967c4019a5eca01c0cf356b7))
* **event-sim:** the film's restart lobby runs only the laps left after the red flag ([#1472](https://github.com/jegr78/gt-racing-broadcast/issues/1472)) ([b06fac9](https://github.com/jegr78/gt-racing-broadcast/commit/b06fac914bc709ba8568b65a6c6282660eb981ab))
* **event-sim:** the loopback fakes cut a blocked reader on Windows too ([#1452](https://github.com/jegr78/gt-racing-broadcast/issues/1452)) ([a4b5226](https://github.com/jegr78/gt-racing-broadcast/commit/a4b5226326aafdc1a632b717204d9ed3c3a993d4))
* **event-sim:** the next stint's lobby opens as the leader starts its second to last lap ([#1551](https://github.com/jegr78/gt-racing-broadcast/issues/1551)) ([d20eb18](https://github.com/jegr78/gt-racing-broadcast/commit/d20eb18c0d763078d53dac1402256e06269ee020))
* **event-sim:** the public timing shots of the full race wait out the public delay ([#1533](https://github.com/jegr78/gt-racing-broadcast/issues/1533)) ([3ff4bd1](https://github.com/jegr78/gt-racing-broadcast/commit/3ff4bd1df9e8609a9430d4708e29d4a33c46daf7))
* **event-sim:** the record watchdog counts compressed and swapped memory on macOS ([#1356](https://github.com/jegr78/gt-racing-broadcast/issues/1356)) ([f30b76d](https://github.com/jegr78/gt-racing-broadcast/commit/f30b76d6c0850cb170fe1e3c55127219c207276c))
* **event-sim:** the simulated drivers keep wall time when a tick runs slow ([#1349](https://github.com/jegr78/gt-racing-broadcast/issues/1349)) ([48969cd](https://github.com/jegr78/gt-racing-broadcast/commit/48969cd220b057d7c548643d37cc23dad4794a05))
* **event-sim:** the simulated Sheet knows the SPLIT macro's Driver Swaps text ([#1322](https://github.com/jegr78/gt-racing-broadcast/issues/1322)) ([c90b3fc](https://github.com/jegr78/gt-racing-broadcast/commit/c90b3fc2b8cbe40626f990b415e2c5d74cf234dd))
* **event-sim:** the viewer's read waits out the public timing's delay ([#1518](https://github.com/jegr78/gt-racing-broadcast/issues/1518)) ([8802600](https://github.com/jegr78/gt-racing-broadcast/commit/8802600810e62b3abbd9897a885a4e38fa059bd5))
* **event-sim:** viewer reads of fresh timing wait out the public timing's 30 s delay ([#1521](https://github.com/jegr78/gt-racing-broadcast/issues/1521)) ([e295034](https://github.com/jegr78/gt-racing-broadcast/commit/e2950340f3984446a35fe3b33995f05534f15ca5))
* **event-video:** long captions shrink or wrap instead of ending in an ellipsis, and the stage tests run in CI ([#1411](https://github.com/jegr78/gt-racing-broadcast/issues/1411)) ([10d66bd](https://github.com/jegr78/gt-racing-broadcast/commit/10d66bdabd3272ce6d85c686ad8ed2affe772048))
* **event-video:** the walkthrough film shows each program change under its caption ([#1555](https://github.com/jegr78/gt-racing-broadcast/issues/1555)) ([2970576](https://github.com/jegr78/gt-racing-broadcast/commit/2970576ebaee30a2a126111c41da06f780290e56))
* **event:** Start event switches a running relay to the mode it asks for ([#1277](https://github.com/jegr78/gt-racing-broadcast/issues/1277)) ([b243a81](https://github.com/jegr78/gt-racing-broadcast/commit/b243a81a519ef8eaef4f5bd23779b071170ca2e7))
* **event:** Start event switches mode only off air; simulation never reaches a live relay or the internet ([#1282](https://github.com/jegr78/gt-racing-broadcast/issues/1282)) ([582e41c](https://github.com/jegr78/gt-racing-broadcast/commit/582e41c1c8ac86b92569b0478003111c8281e0da))
* **film:** the contact sheet shows a page's last frame when its file ends before the timeline says ([#1434](https://github.com/jegr78/gt-racing-broadcast/issues/1434)) ([2ff10a3](https://github.com/jegr78/gt-racing-broadcast/commit/2ff10a3e84fa0632625be1bd701ad3a730b2ca7a))
* **league:** SEND AGAIN after DISCARD sends the result that was sent ([#1502](https://github.com/jegr78/gt-racing-broadcast/issues/1502)) ([6b62b45](https://github.com/jegr78/gt-racing-broadcast/commit/6b62b453431a1f8d3137d5c9c2df44b5ee2e337a))
* **league:** the status file lock waits out a lock file Windows still deletes ([#1360](https://github.com/jegr78/gt-racing-broadcast/issues/1360)) ([7e31c4c](https://github.com/jegr78/gt-racing-broadcast/commit/7e31c4ca6e44f0a050df677427c98ed5146ee9ad))
* **obs, timing:** one race timer on program, no qualifying label in the race and a public timer without lobby laps ([#1370](https://github.com/jegr78/gt-racing-broadcast/issues/1370)) ([d8712f7](https://github.com/jegr78/gt-racing-broadcast/commit/d8712f7230c6122c7916a23824a99ba51e69aad4))
* **obs:** the HUD's team brand captions sit inside the frame ([#1381](https://github.com/jegr78/gt-racing-broadcast/issues/1381)) ([1f6022c](https://github.com/jegr78/gt-racing-broadcast/commit/1f6022c263c0a885b876000e1b509c74f137d81b))
* **obs:** the live timing table is opaque in OBS, not only in a browser ([#1426](https://github.com/jegr78/gt-racing-broadcast/issues/1426)) ([88ef299](https://github.com/jegr78/gt-racing-broadcast/commit/88ef29901096c6b2e4c093af1562ba15771b60ee))
* **overlay:** a bold font cut renders bold, not the regular file ([#1187](https://github.com/jegr78/gt-racing-broadcast/issues/1187)) ([5a82b19](https://github.com/jegr78/gt-racing-broadcast/commit/5a82b19247866e09ddfadd8daedd24b7967ad752))
* **overlay:** a saved layout keeps page colour variables, so custom CSS can recolour panels ([#1194](https://github.com/jegr78/gt-racing-broadcast/issues/1194)) ([23ee096](https://github.com/jegr78/gt-racing-broadcast/commit/23ee096f7a486f13373b8ccaa0c2b56fe077cd0e))
* **overlay:** the builder canvas previews :root rules of the custom CSS ([#1188](https://github.com/jegr78/gt-racing-broadcast/issues/1188)) ([1333e13](https://github.com/jegr78/gt-racing-broadcast/commit/1333e13beaebb831aef0f76cce1454b9cb2a66c6)), closes [#1180](https://github.com/jegr78/gt-racing-broadcast/issues/1180)
* **overlay:** the builder's sample tower rows show the fuel column ([#1189](https://github.com/jegr78/gt-racing-broadcast/issues/1189)) ([451b41e](https://github.com/jegr78/gt-racing-broadcast/commit/451b41eed0a187380e67fb3bc4575c388e45bf57))
* **overlay:** the live timing tower requests no sample brand logo ([#1320](https://github.com/jegr78/gt-racing-broadcast/issues/1320)) ([4e54f47](https://github.com/jegr78/gt-racing-broadcast/commit/4e54f4785f12b7db6644cf1d8e9b4eec45c1922c))
* **panel:** the status strip no longer moves the panel up and down ([#1553](https://github.com/jegr78/gt-racing-broadcast/issues/1553)) ([de5efa6](https://github.com/jegr78/gt-racing-broadcast/commit/de5efa640fe1a089c22a6599b10c46f3d1ba63d8))
* **panel:** toggles switch from the state they show, idle previews stay quiet, relay restart resumes ([#1270](https://github.com/jegr78/gt-racing-broadcast/issues/1270)) ([57faeec](https://github.com/jegr78/gt-racing-broadcast/commit/57faeec8244cac5bbacfe873d688bc02714a16af))
* **race-control:** the race table fits the desk again with a lapped car and several tyre sets ([#1487](https://github.com/jegr78/gt-racing-broadcast/issues/1487)) ([6b6991b](https://github.com/jegr78/gt-racing-broadcast/commit/6b6991ba036f17270faad9a20f46636c19e77a61))
* **race:** a compound entered during a DC names the rejoin's set, not the used one ([#1490](https://github.com/jegr78/gt-racing-broadcast/issues/1490)) ([12a061e](https://github.com/jegr78/gt-racing-broadcast/commit/12a061e326e9ae2c9e6d8a2ecbc9d7c979699a8b))
* **race:** a finished race keeps its result and gaps across a relay restart ([#1538](https://github.com/jegr78/gt-racing-broadcast/issues/1538)) ([#1544](https://github.com/jegr78/gt-racing-broadcast/issues/1544)) ([3fdbf57](https://github.com/jegr78/gt-racing-broadcast/commit/3fdbf57e44423a12431d2d7f3fc252d1c2865d6a))
* **race:** a race finished at its flag keeps its first flag's team across a relay restart ([#1546](https://github.com/jegr78/gt-racing-broadcast/issues/1546)) ([4d3b30e](https://github.com/jegr78/gt-racing-broadcast/commit/4d3b30e40c321cfc859325a839c5bfe2227f11a4))
* **race:** a restarted relay keeps 15 minutes of distance history, so a red flag soon after still gives a lapped car its GO delay ([#1548](https://github.com/jegr78/gt-racing-broadcast/issues/1548)) ([d919ae9](https://github.com/jegr78/gt-racing-broadcast/commit/d919ae993b8e9da53c097c5596b4dba33d592068))
* **race:** a running race keeps its distance, pit stops and drivers across a relay restart ([#1542](https://github.com/jegr78/gt-racing-broadcast/issues/1542)) ([#1543](https://github.com/jegr78/gt-racing-broadcast/issues/1543)) ([5c7ef81](https://github.com/jegr78/gt-racing-broadcast/commit/5c7ef818027e3bafd78eb81a4bcc756e5e21aafd))
* **race:** a team's driver change follows its own cars, not NEXT, with no time limit ([#1445](https://github.com/jegr78/gt-racing-broadcast/issues/1445)) ([1612c9e](https://github.com/jegr78/gt-racing-broadcast/commit/1612c9e8f7239849a3eadf4740991fdb309f768d))
* **race:** keep race state writes in step with the race ([#1501](https://github.com/jegr78/gt-racing-broadcast/issues/1501)) ([54caf65](https://github.com/jegr78/gt-racing-broadcast/commit/54caf6562c52e57a7c6a950f462303aed2c27a4c))
* **radio:** count race laps after a formation lap or a lap to the box ([#1119](https://github.com/jegr78/gt-racing-broadcast/issues/1119)) ([5e52234](https://github.com/jegr78/gt-racing-broadcast/commit/5e52234c32c3077384df7d36529014afa385cabe))
* **relay:** a feed cover never shows a still of another serve and is never transparent ([#1332](https://github.com/jegr78/gt-racing-broadcast/issues/1332)) ([5ae5672](https://github.com/jegr78/gt-racing-broadcast/commit/5ae5672448d62c82dca22a0ecb84946e94a00f31)), closes [#1323](https://github.com/jegr78/gt-racing-broadcast/issues/1323)
* **relay:** a feed that played past the motion fallback keeps its cover down when its picture changes ([#1550](https://github.com/jegr78/gt-racing-broadcast/issues/1550)) ([674498d](https://github.com/jegr78/gt-racing-broadcast/commit/674498d9c5030d05342f86385b30dd650b905bee))
* **relay:** a Setup push that raises never stops the field's later pushes ([#1508](https://github.com/jegr78/gt-racing-broadcast/issues/1508)) ([73e91d7](https://github.com/jegr78/gt-racing-broadcast/commit/73e91d73be17287c52ac464ea8e06040155934c7))
* **relay:** bind the control port before the first Sheet read so a slow first start comes up ([#1285](https://github.com/jegr78/gt-racing-broadcast/issues/1285)) ([487e332](https://github.com/jegr78/gt-racing-broadcast/commit/487e3325a72d3ab2266a4a82efe28f81c2d9f35a))
* **relay:** encode the snapshot redirect target instead of echoing the query ([#1170](https://github.com/jegr78/gt-racing-broadcast/issues/1170)) ([0a10af2](https://github.com/jegr78/gt-racing-broadcast/commit/0a10af227675adeca2d86b138fd51371357be87d))
* **relay:** Finish after GT7's race finish countdown freezes the cars still running at their last gap ([#1399](https://github.com/jegr78/gt-racing-broadcast/issues/1399)) ([5248d0c](https://github.com/jegr78/gt-racing-broadcast/commit/5248d0c43ada03d3ed01e0506fc4104740ee1407))
* **relay:** never air a local stint without the commentary mic ([#1125](https://github.com/jegr78/gt-racing-broadcast/issues/1125)) ([55755ef](https://github.com/jegr78/gt-racing-broadcast/commit/55755ef3681715417a10938fad2e87b2f42b67a0))
* **relay:** publisher, red flag banner, approval and rate limit findings from the 1.16 range review ([#1222](https://github.com/jegr78/gt-racing-broadcast/issues/1222)) ([bc5eb94](https://github.com/jegr78/gt-racing-broadcast/commit/bc5eb948093502657aa83c3f5ed48a9e9fbeb915))
* **relay:** push each Setup field's newest value in order and lock the live timing and HUD automatics ([#1503](https://github.com/jegr78/gt-racing-broadcast/issues/1503)) ([c9420bf](https://github.com/jegr78/gt-racing-broadcast/commit/c9420bf15a5eb8e4dfed75dfcf164a07b191e0cc))
* **relay:** Race Control lowers only a Standby Cover it raised itself ([#1150](https://github.com/jegr78/gt-racing-broadcast/issues/1150)) ([8c2720d](https://github.com/jegr78/gt-racing-broadcast/commit/8c2720d4a20ccd878d3e9e5a8dd9ff3f850e288f))
* **relay:** relay, driver ingest and lap loss fixes from the v1.15.0 review ([#1164](https://github.com/jegr78/gt-racing-broadcast/issues/1164)) ([75bc497](https://github.com/jegr78/gt-racing-broadcast/commit/75bc4970f146cb187336422f995adadb2b61115a))
* **relay:** runtime robustness from the v1.5.0 review ([#1152](https://github.com/jegr78/gt-racing-broadcast/issues/1152)) ([48b00d6](https://github.com/jegr78/gt-racing-broadcast/commit/48b00d6d22fbd9f528efa6af49d55c227b202120))
* **relay:** strip line breaks from the snapshot redirect so CodeQL sees the guard ([#1171](https://github.com/jegr78/gt-racing-broadcast/issues/1171)) ([b9d9d8b](https://github.com/jegr78/gt-racing-broadcast/commit/b9d9d8b68b20283c0540f34ca7302bab54b1aeb1))
* **relay:** the start marker creates the runtime dir; spawn tests never write it ([#1293](https://github.com/jegr78/gt-racing-broadcast/issues/1293)) ([fcbb3a7](https://github.com/jegr78/gt-racing-broadcast/commit/fcbb3a739ae8dc69eed8a68cdd63812213df1b9e))
* remaining findings from the v1.5.0 review ([#1158](https://github.com/jegr78/gt-racing-broadcast/issues/1158)) ([7a39e18](https://github.com/jegr78/gt-racing-broadcast/commit/7a39e1803faf83389b4df0f6f4cd1adb0d489e6b))
* resolve CodeQL notes from the v1.15.0 review fixes ([#1166](https://github.com/jegr78/gt-racing-broadcast/issues/1166)) ([c7460c1](https://github.com/jegr78/gt-racing-broadcast/commit/c7460c134aa0ed247d98eafc88d1de97affdc4b7))
* **security:** hardening from the v1.5.0 security review ([#1157](https://github.com/jegr78/gt-racing-broadcast/issues/1157)) ([81b1d95](https://github.com/jegr78/gt-racing-broadcast/commit/81b1d95405f3387defc4765e0d0fa773394992ec))
* **sender:** a Ctrl+C right after the start line stops like any Ctrl+C ([#1432](https://github.com/jegr78/gt-racing-broadcast/issues/1432)) ([ca9c105](https://github.com/jegr78/gt-racing-broadcast/commit/ca9c105717baf0a86edb3a54e1f1aa55072fb4ef))
* **sender:** every upload branch assigns the uploader, so no path reads it unset ([#1402](https://github.com/jegr78/gt-racing-broadcast/issues/1402)) ([160f675](https://github.com/jegr78/gt-racing-broadcast/commit/160f6750a65da9c45978c643a7c0dbca83c9369c))
* **sender:** keep one connection to the relay open so many senders fit through Funnel ([#1288](https://github.com/jegr78/gt-racing-broadcast/issues/1288)) ([78f6fae](https://github.com/jegr78/gt-racing-broadcast/commit/78f6fae8f48a2357a9ebf82ceda30dcbf2839249))
* solo event reports and the final stop announcement ([#1159](https://github.com/jegr78/gt-racing-broadcast/issues/1159)) ([ceea133](https://github.com/jegr78/gt-racing-broadcast/commit/ceea133464c52029bf2f1fa39707c801f993562d))
* **telemetry:** a race rebuilt mid-race counts the cars from their own laps ([#1149](https://github.com/jegr78/gt-racing-broadcast/issues/1149)) ([236013a](https://github.com/jegr78/gt-racing-broadcast/commit/236013aa5e977905cc319a2cd208bfdb3e3212b6))
* **telemetry:** date a sender's backlog from before the outage and harden the sender ([#1504](https://github.com/jegr78/gt-racing-broadcast/issues/1504)) ([fdeb8f0](https://github.com/jegr78/gt-racing-broadcast/commit/fdeb8f01abf8261ac5c2ea6170874ade5bf5cd36))
* **telemetry:** driver race and dashboard fixes from the v1.15.0 review ([#1163](https://github.com/jegr78/gt-racing-broadcast/issues/1163)) ([59cdb0d](https://github.com/jegr78/gt-racing-broadcast/commit/59cdb0da9f3f29d1bf46864160b057105cf15f24))
* **telemetry:** driver race and desk findings from the v1.5.0 review ([#1156](https://github.com/jegr78/gt-racing-broadcast/issues/1156)) ([6e54d69](https://github.com/jegr78/gt-racing-broadcast/commit/6e54d6979529de322a3355a8bcf7dc28fee820ca))
* **telemetry:** log only the exception type of a failing race hook (CodeQL py/log-injection [#301](https://github.com/jegr78/gt-racing-broadcast/issues/301)) ([#1139](https://github.com/jegr78/gt-racing-broadcast/issues/1139)) ([05551bf](https://github.com/jegr78/gt-racing-broadcast/commit/05551bf5a54e17974a69639f31b678dad5e7f1a7))
* **telemetry:** release a red flag in the same lobby, keep the lap count after a restart, drop corrections with the race ([#1143](https://github.com/jegr78/gt-racing-broadcast/issues/1143)) ([636fd4d](https://github.com/jegr78/gt-racing-broadcast/commit/636fd4d51e9c6114b7fc797eca6233367cf6a76b))
* **telemetry:** sender binds the interface that reaches the console, not all interfaces ([#1110](https://github.com/jegr78/gt-racing-broadcast/issues/1110)) ([#1136](https://github.com/jegr78/gt-racing-broadcast/issues/1136)) ([de23164](https://github.com/jegr78/gt-racing-broadcast/commit/de2316466289d2ab3a8ea26184f3389f48c6e3a7))
* **tests:** each test file runs in a temp dir of its own that the runner removes ([#1524](https://github.com/jegr78/gt-racing-broadcast/issues/1524)) ([b3daba0](https://github.com/jegr78/gt-racing-broadcast/commit/b3daba055273788d6721f89818d1a8d7aaee4928))
* **tests:** the sender check test refuses the dead target itself instead of waiting for an ICMP reply ([#1525](https://github.com/jegr78/gt-racing-broadcast/issues/1525)) ([cdc79ca](https://github.com/jegr78/gt-racing-broadcast/commit/cdc79ca806111a8e4e2f6a86a5f9bfb19e22adb1))
* **timing:** a car crossing right after the flag finishes there whatever order its data arrives ([#1207](https://github.com/jegr78/gt-racing-broadcast/issues/1207)) ([922c049](https://github.com/jegr78/gt-racing-broadcast/commit/922c049057770998b2504704860cbfaf5a95de8e))
* **timing:** a finisher with fewer laps reads lapped overall and in its class ([#1203](https://github.com/jegr78/gt-racing-broadcast/issues/1203)) ([09f7be1](https://github.com/jegr78/gt-racing-broadcast/commit/09f7be1a89c4b16f9946118c80041884c7f0bc55))
* **timing:** a keep restart starts every car from the leader's frozen distance and gaps leave out the stoppage ([#1209](https://github.com/jegr78/gt-racing-broadcast/issues/1209)) ([626c80f](https://github.com/jegr78/gt-racing-broadcast/commit/626c80f7c04288399561745428d455366240a886))
* **timing:** a lapped car's gap after a restart leaves out its way out of the box ([#1213](https://github.com/jegr78/gt-racing-broadcast/issues/1213)) ([d589364](https://github.com/jegr78/gt-racing-broadcast/commit/d589364701dd1c17972ab39892b6580b9599acb1))
* **timing:** a race reset ends the old race's open disconnects ([#1202](https://github.com/jegr78/gt-racing-broadcast/issues/1202)) ([8a75fb5](https://github.com/jegr78/gt-racing-broadcast/commit/8a75fb5d1faf0f9c4b93bd06b9b128b65a4a1fa1))
* **timing:** a rejoin counts from where the leader's old car stopped, not from the switch ([#1208](https://github.com/jegr78/gt-racing-broadcast/issues/1208)) ([cfd84ca](https://github.com/jegr78/gt-racing-broadcast/commit/cfd84ca63eeee2defcdcc156e781bd3fca756872))
* **timing:** class laps stop at their count and the desks keep exact times for cars lapped in their class ([#1199](https://github.com/jegr78/gt-racing-broadcast/issues/1199)) ([a8587cc](https://github.com/jegr78/gt-racing-broadcast/commit/a8587ccb45948d8427cd7390f4288cd59418d799))
* **timing:** desk, tower, cockpit and public page findings from the 1.16 range review ([#1221](https://github.com/jegr78/gt-racing-broadcast/issues/1221)) ([bec3ebe](https://github.com/jegr78/gt-racing-broadcast/commit/bec3ebe10834c0024c8e0792a5ef17cffb13f728))
* **timing:** every car leaving the next lobby's box takes its entry over ([#1212](https://github.com/jegr78/gt-racing-broadcast/issues/1212)) ([a7fabdc](https://github.com/jegr78/gt-racing-broadcast/commit/a7fabdc12ad2dc0907e42dfca83e12f2b85251bc))
* **timing:** final lap flags only the leader first, and a keep restart finish follows the line ([#1236](https://github.com/jegr78/gt-racing-broadcast/issues/1236)) ([1aa08b1](https://github.com/jegr78/gt-racing-broadcast/commit/1aa08b1dc9080349bc134562c4f8990b500ebddd))
* **timing:** finish by crossing moment and undo DNF under a red flag, from the 1.16 range review ([#1223](https://github.com/jegr78/gt-racing-broadcast/issues/1223)) ([40d5f6f](https://github.com/jegr78/gt-racing-broadcast/commit/40d5f6f92c2360ce757d3e8a80d7dbc5f72dd4b7))
* **timing:** lapped cars keep their gap and lap count through a driver change ([#1237](https://github.com/jegr78/gt-racing-broadcast/issues/1237)) ([6954fbf](https://github.com/jegr78/gt-racing-broadcast/commit/6954fbf52cd001deced56af941642e6fb33bc6d2))
* **timing:** no negative gap after the finish when a car ranked ahead takes the flag later ([#1172](https://github.com/jegr78/gt-racing-broadcast/issues/1172)) ([ceeb2b4](https://github.com/jegr78/gt-racing-broadcast/commit/ceeb2b42c49de0222e8f08359eea674c53a0d441))
* **timing:** public timing page and host fixes from the v1.15.0 review ([#1165](https://github.com/jegr78/gt-racing-broadcast/issues/1165)) ([b3cf3a0](https://github.com/jegr78/gt-racing-broadcast/commit/b3cf3a0cc8bacebb02728903a6630826ba87aba8))
* **timing:** run 8 findings: finish short of the line, same-moment order, desk colours and senders table ([#1218](https://github.com/jegr78/gt-racing-broadcast/issues/1218)) ([b1d88b2](https://github.com/jegr78/gt-racing-broadcast/commit/b1d88b29f14cfb71751f77fce6b7bf2229bbc82b))
* **timing:** the endurance flag and lap header follow the final lobby on the road ([#1201](https://github.com/jegr78/gt-racing-broadcast/issues/1201)) ([0648a80](https://github.com/jegr78/gt-racing-broadcast/commit/0648a8031b1cea198381300d11ee6736b68fd0a2))
* **timing:** the live order follows the road after the flag and while a sender is silent ([#1219](https://github.com/jegr78/gt-racing-broadcast/issues/1219)) ([1b918d9](https://github.com/jegr78/gt-racing-broadcast/commit/1b918d9b5931fb45f93ad48d29d9c70b820da5ea))
* **timing:** the recording keeps the final classification and running cars keep their gap to a finished car ([#1211](https://github.com/jegr78/gt-racing-broadcast/issues/1211)) ([819a8a3](https://github.com/jegr78/gt-racing-broadcast/commit/819a8a3e7e2ba8be8cfd91842cd08b08b04b32a0))
* **timing:** track map dots stay on the racing line ([#1183](https://github.com/jegr78/gt-racing-broadcast/issues/1183)) ([d4ebe1e](https://github.com/jegr78/gt-racing-broadcast/commit/d4ebe1e84083838109c46548319b100285fec331))
* **ui:** Control Center, CLI and AI robustness from the v1.5.0 review ([#1155](https://github.com/jegr78/gt-racing-broadcast/issues/1155)) ([b6f04e8](https://github.com/jegr78/gt-racing-broadcast/commit/b6f04e80923aa6cbc4355d98e00838849087fb98))
* **ui:** event settings refuse a switched league, and the build checks every league secret ([#1506](https://github.com/jegr78/gt-racing-broadcast/issues/1506)) ([d6b878b](https://github.com/jegr78/gt-racing-broadcast/commit/d6b878b9944204a3c72c793e9ae6239d0f9b65c0))
* **ui:** show the relay's idle-sleep block on the Home view too ([#1122](https://github.com/jegr78/gt-racing-broadcast/issues/1122)) ([291578b](https://github.com/jegr78/gt-racing-broadcast/commit/291578b8805f73afc43898dbf0f36e031bb72c69))
* **ui:** the builder never runs a layout's font name and writes only the tab's league ([#1151](https://github.com/jegr78/gt-racing-broadcast/issues/1151)) ([22207e8](https://github.com/jegr78/gt-racing-broadcast/commit/22207e8e4ba2ea4e4360c52946a23de3d4e4f7f9))
* **ui:** the race review download names the file from the folder listing, not the request ([#1454](https://github.com/jegr78/gt-racing-broadcast/issues/1454)) ([9d62d27](https://github.com/jegr78/gt-racing-broadcast/commit/9d62d27dd9f271de121b10c1575b9fafd6d55da0))


### Miscellaneous Chores

* release 2.0.0 ([#1446](https://github.com/jegr78/gt-racing-broadcast/issues/1446)) ([ba02e8a](https://github.com/jegr78/gt-racing-broadcast/commit/ba02e8ae3b28a14a858a6605d8ef0e3bb6ab1260))

## [1.15.0](https://github.com/jegr78/gt-racing-broadcast/compare/v1.14.1...v1.15.0) (2026-11-10)


### Features

* **builder:** preserve element aspect ratios during resize ([#1011](https://github.com/jegr78/gt-racing-broadcast/issues/1011)) ([1a98d9a](https://github.com/jegr78/gt-racing-broadcast/commit/1a98d9a5d9d25ad203550ffa326c6adf6a695af3))
* **coach:** add explicit calibration and stable personal references ([#999](https://github.com/jegr78/gt-racing-broadcast/issues/999)) ([8ebb6c6](https://github.com/jegr78/gt-racing-broadcast/commit/8ebb6c619f0b4980a4232e512ff129d4134d38f7))
* **coach:** add private driver training controls and native questions ([#1003](https://github.com/jegr78/gt-racing-broadcast/issues/1003)) ([562c44b](https://github.com/jegr78/gt-racing-broadcast/commit/562c44b89cb6e32317a3562a358d72a5377203a6))
* **coach:** ground live lap experiments in measured evidence ([#1000](https://github.com/jegr78/gt-racing-broadcast/issues/1000)) ([6b8ae3b](https://github.com/jegr78/gt-racing-broadcast/commit/6b8ae3b3f7645cb2733fa710e241d4be2dcd32d1))
* **coach:** retain focus and verify repeated baseline progress ([#1001](https://github.com/jegr78/gt-racing-broadcast/issues/1001)) ([77aa0b5](https://github.com/jegr78/gt-racing-broadcast/commit/77aa0b5ace8072c5de7b3d5bc2abc764153f5efb))
* **coach:** retain private training history and context-safe debriefs ([#1004](https://github.com/jegr78/gt-racing-broadcast/issues/1004)) ([f163f98](https://github.com/jegr78/gt-racing-broadcast/commit/f163f988154f9091e5c64691054273a98920520a))
* **coach:** schedule private live feedback through native radio ([#1002](https://github.com/jegr78/gt-racing-broadcast/issues/1002)) ([b2caa65](https://github.com/jegr78/gt-racing-broadcast/commit/b2caa658778ec1e3b86c7a47c3931d3ed998ea01))
* **console:** add a read-only radio messages display ([#1046](https://github.com/jegr78/gt-racing-broadcast/issues/1046)) ([3b7cf32](https://github.com/jegr78/gt-racing-broadcast/commit/3b7cf320759cbe0fe8ebf43d81a8340d9652fd4e))
* **console:** add document links inside Event Notes ([#1015](https://github.com/jegr78/gt-racing-broadcast/issues/1015)) ([c7b14cf](https://github.com/jegr78/gt-racing-broadcast/commit/c7b14cfd0693d20c0cd3b608d641547d1c941dfa))
* **console:** dim radio messages past their validity ([#1058](https://github.com/jegr78/gt-racing-broadcast/issues/1058)) ([21b40fe](https://github.com/jegr78/gt-racing-broadcast/commit/21b40fe76505c6ccc99339fa6aba1f82d76351ac))
* **console:** remove the message lists from the driver desk ([#1062](https://github.com/jegr78/gt-racing-broadcast/issues/1062)) ([9d58cd6](https://github.com/jegr78/gt-racing-broadcast/commit/9d58cd6427cf03ccddc424ddb7f0dc5f72f3720d))
* **engineer:** show the predicted lap time on the Race Engineer desk ([#1020](https://github.com/jegr78/gt-racing-broadcast/issues/1020)) ([7f79470](https://github.com/jegr78/gt-racing-broadcast/commit/7f79470e3ffb286cc4bc0300e4f9c563b2c0c7f6))
* **hud:** show AI Race Engineer and AI Coach messages in their own HUD slots ([#1040](https://github.com/jegr78/gt-racing-broadcast/issues/1040)) ([ab2b5f4](https://github.com/jegr78/gt-racing-broadcast/commit/ab2b5f4701f9224ee565832310f5e3c0c3653d4c))
* **radio:** add bounded Studio-Q speech and grounded live explanations ([#994](https://github.com/jegr78/gt-racing-broadcast/issues/994)) ([3fea370](https://github.com/jegr78/gt-racing-broadcast/commit/3fea3701dd29585f90415143c1bdca38127ae6ba))
* **radio:** add explicit driver access and revisioned race setup ([#990](https://github.com/jegr78/gt-racing-broadcast/issues/990)) ([cfe44da](https://github.com/jegr78/gt-racing-broadcast/commit/cfe44da62e2a0861f29753f04f59087fe19df0f4))
* **radio:** add fixed answers for position, laps to go, fuel to the finish and tyre age ([#1078](https://github.com/jegr78/gt-racing-broadcast/issues/1078)) ([f178d39](https://github.com/jegr78/gt-racing-broadcast/commit/f178d39382a60f00245cd26ec107fc48d31660d8))
* **radio:** add lap updates and an earlier pace trend ([#1059](https://github.com/jegr78/gt-racing-broadcast/issues/1059)) ([8508c3e](https://github.com/jegr78/gt-racing-broadcast/commit/8508c3e072e933a4579a36c317dc45013ae8eb37))
* **radio:** add local Kokoro speech as the default engine ([#1052](https://github.com/jegr78/gt-racing-broadcast/issues/1052)) ([8dc0745](https://github.com/jegr78/gt-racing-broadcast/commit/8dc074565027f9c0dab599fc78f5955010e83e0c))
* **radio:** add native voice questions and shared driver views ([#996](https://github.com/jegr78/gt-racing-broadcast/issues/996)) ([41253b4](https://github.com/jegr78/gt-racing-broadcast/commit/41253b4584d87d060300284d4b65cfda4ef553da))
* **radio:** answer lap questions and explain unsupported prompts ([#1071](https://github.com/jegr78/gt-racing-broadcast/issues/1071)) ([2aae24f](https://github.com/jegr78/gt-racing-broadcast/commit/2aae24f364021833622c2ef3f94ad40f9121b8ff))
* **radio:** ask the driver for the session setup in a short voice interview ([#1089](https://github.com/jegr78/gt-racing-broadcast/issues/1089)) ([b4edfaa](https://github.com/jegr78/gt-racing-broadcast/commit/b4edfaa9b79cfd963eb6f835724e8a8f3ddb3838))
* **radio:** assess fuel range and comparable multi-lap pace ([#992](https://github.com/jegr78/gt-racing-broadcast/issues/992)) ([bd151fc](https://github.com/jegr78/gt-racing-broadcast/commit/bd151fc4bb403dd858b26833846313b0c2f00dea))
* **radio:** attribute messages to AI Race Engineer or AI Coach and gate each ([#1036](https://github.com/jegr78/gt-racing-broadcast/issues/1036)) ([829ee39](https://github.com/jegr78/gt-racing-broadcast/commit/829ee39b5ab793b404a3c99b9cab62c7ae31a104))
* **radio:** call position changes within a lap ([#1103](https://github.com/jegr78/gt-racing-broadcast/issues/1103)) ([9af19b1](https://github.com/jegr78/gt-racing-broadcast/commit/9af19b1612a96e523cbaa4c199b2ac3f61d3274e))
* **radio:** keep the race setup and radio messages with the telemetry recording ([#1083](https://github.com/jegr78/gt-racing-broadcast/issues/1083)) ([6a5e78b](https://github.com/jegr78/gt-racing-broadcast/commit/6a5e78b48d0b8f9a8226a6f7a9b51c82875d0984))
* **radio:** prepare grounded live voice answers ([#1073](https://github.com/jegr78/gt-racing-broadcast/issues/1073)) ([ccc4c13](https://github.com/jegr78/gt-racing-broadcast/commit/ccc4c13e6e40b0074509b2967ae408d6d8cf258b))
* **radio:** report position and laps to go, close the race, keep pace factual ([#1068](https://github.com/jegr78/gt-racing-broadcast/issues/1068)) ([392793b](https://github.com/jegr78/gt-racing-broadcast/commit/392793b7a785889fcd83056690a2c563dcd173e6))
* **radio:** separate AI Race Engineer and AI Coach in the driver view and Control Center ([#1039](https://github.com/jegr78/gt-racing-broadcast/issues/1039)) ([55762f4](https://github.com/jegr78/gt-racing-broadcast/commit/55762f47860504fcf358f789cc65808aedac70f6))
* **radio:** separate AI Race Engineer and AI Coach switches, one coach training per profile ([#1032](https://github.com/jegr78/gt-racing-broadcast/issues/1032)) ([ec89fcb](https://github.com/jegr78/gt-racing-broadcast/commit/ec89fcbff7e180922e51e04aaa7b2fbf6429a29a))
* **radio:** set up the race and confirm tyre changes by voice ([#1081](https://github.com/jegr78/gt-racing-broadcast/issues/1081)) ([daba050](https://github.com/jegr78/gt-racing-broadcast/commit/daba05069659a16a68f0904fd49e03f43ed9e793))
* **radio:** share bounded messages and exclusive native playback work ([#993](https://github.com/jegr78/gt-racing-broadcast/issues/993)) ([ff99386](https://github.com/jegr78/gt-racing-broadcast/commit/ff9938640bfa063c91df8c6a5a1961cdf4e72c89))
* **radio:** show a message's text when its audio starts ([#1051](https://github.com/jegr78/gt-racing-broadcast/issues/1051)) ([5e8a963](https://github.com/jegr78/gt-racing-broadcast/commit/5e8a963de3b9690b72ebed0daf4bc60bfe471a1c))
* **radio:** speak numbers clearly, name the fastest lap, format lap times ([#1060](https://github.com/jegr78/gt-racing-broadcast/issues/1060)) ([e66e719](https://github.com/jegr78/gt-racing-broadcast/commit/e66e719700f69adcd76d541b06546ecd6ffe1fa8))
* **relay:** refresh in-use cookie jars from a browser automatically ([#1094](https://github.com/jegr78/gt-racing-broadcast/issues/1094)) ([586e9f0](https://github.com/jegr78/gt-racing-broadcast/commit/586e9f0dc6f367c53eda04a9e657d2b6ea20d029)), closes [#1092](https://github.com/jegr78/gt-racing-broadcast/issues/1092)
* **telemetry:** use the radio journal in reports and AI analysis packages ([#1085](https://github.com/jegr78/gt-racing-broadcast/issues/1085)) ([ece1f31](https://github.com/jegr78/gt-racing-broadcast/commit/ece1f31a20cc82381cf604e0347514ce432b2546))
* **ui:** complete operator controls and recover builder reads ([#1072](https://github.com/jegr78/gt-racing-broadcast/issues/1072)) ([a66ba33](https://github.com/jegr78/gt-racing-broadcast/commit/a66ba33b6a05498638b2612819fbd84e37568972))
* **ui:** run the radio voice actions from the Control Center ([#1049](https://github.com/jegr78/gt-racing-broadcast/issues/1049)) ([239bfda](https://github.com/jegr78/gt-racing-broadcast/commit/239bfdae14dd88aa2650307b81458567a5d5ac0b))


### Bug Fixes

* **ci:** synchronize coach browser reference selection ([#1008](https://github.com/jegr78/gt-racing-broadcast/issues/1008)) ([53e95d1](https://github.com/jegr78/gt-racing-broadcast/commit/53e95d12058d85f39f41098d6d9ea031996478ec))
* **coach:** preserve cancellation and current private evidence ([#1007](https://github.com/jegr78/gt-racing-broadcast/issues/1007)) ([49bba18](https://github.com/jegr78/gt-racing-broadcast/commit/49bba18d34a1e338b5be705e92c75408475fbd5c))
* **console:** retry a failed Event Info poll after 5 s instead of 30 s ([#1044](https://github.com/jegr78/gt-racing-broadcast/issues/1044)) ([f737088](https://github.com/jegr78/gt-racing-broadcast/commit/f737088ab2ac78436aa7ae18ef8ad9cd41255966))
* **director:** keep pending submission rows compact ([#1074](https://github.com/jegr78/gt-racing-broadcast/issues/1074)) ([3b42233](https://github.com/jegr78/gt-racing-broadcast/commit/3b42233cd25370e36a8e2f19293f6752be905cca))
* **director:** remove the driver radio card and keep hidden cards hidden ([#1045](https://github.com/jegr78/gt-racing-broadcast/issues/1045)) ([ad24756](https://github.com/jegr78/gt-racing-broadcast/commit/ad24756876b000c1f2bfdf78d29d651b85679a9a))
* **engineer:** compose the desk's theoretical best from larger sectors ([#1017](https://github.com/jegr78/gt-racing-broadcast/issues/1017)) ([f72f8d3](https://github.com/jegr78/gt-racing-broadcast/commit/f72f8d34115c732bafcaa290dfd347557daf4268))
* **engineer:** compose the live theoretical best across laps on one automatic thirds proposal ([#1019](https://github.com/jegr78/gt-racing-broadcast/issues/1019)) ([8024d25](https://github.com/jegr78/gt-racing-broadcast/commit/8024d25e99e4974802b5fc7013156c4ffdd9ae6b))
* **event:** switch the OBS collection before arming a local capture feed ([#1042](https://github.com/jegr78/gt-racing-broadcast/issues/1042)) ([0559fe0](https://github.com/jegr78/gt-racing-broadcast/commit/0559fe08b830aeed8a9ef65e07dbbf455315ff84))
* **health:** silence alerts after final broadcast part ends ([#1010](https://github.com/jegr78/gt-racing-broadcast/issues/1010)) ([f62e0b6](https://github.com/jegr78/gt-racing-broadcast/commit/f62e0b6451b6f09600348cd68f9bcd1aa558ce0c))
* **http:** avoid reverse DNS during listener startup ([#1034](https://github.com/jegr78/gt-racing-broadcast/issues/1034)) ([f2d2e25](https://github.com/jegr78/gt-racing-broadcast/commit/f2d2e254291f2e3a963eac481212aa5ff6593884)), closes [#1033](https://github.com/jegr78/gt-racing-broadcast/issues/1033)
* **logs:** stamp and cap the daemon boot logs ([#1014](https://github.com/jegr78/gt-racing-broadcast/issues/1014)) ([7321b75](https://github.com/jegr78/gt-racing-broadcast/commit/7321b75d735dc1424c672388c739737f7e13dade))
* **radio:** bound speech budgets and verify cleanup lock ownership ([#1070](https://github.com/jegr78/gt-racing-broadcast/issues/1070)) ([c1931d8](https://github.com/jegr78/gt-racing-broadcast/commit/c1931d875af06d465947f0e939e2d5b1cf4971ed))
* **radio:** cap live AI budgets after deadline rounding ([#995](https://github.com/jegr78/gt-racing-broadcast/issues/995)) ([b8dda5a](https://github.com/jegr78/gt-racing-broadcast/commit/b8dda5a233e3bb9d7c5a69ea042a730e726a8556))
* **radio:** drop a misheard wake phrase and accept natural setup phrases ([#1087](https://github.com/jegr78/gt-racing-broadcast/issues/1087)) ([35fbee9](https://github.com/jegr78/gt-racing-broadcast/commit/35fbee970f58787e087c75962674ed2f534d0a0f))
* **radio:** drop the tyre wear note from tyre answers ([#1067](https://github.com/jegr78/gt-racing-broadcast/issues/1067)) ([e630bc2](https://github.com/jegr78/gt-racing-broadcast/commit/e630bc2420ceced1143de506f023bcfbb55052f6))
* **radio:** import the voice model module one way ([#1053](https://github.com/jegr78/gt-racing-broadcast/issues/1053)) ([7ab1fbd](https://github.com/jegr78/gt-racing-broadcast/commit/7ab1fbda97865ebf56d3e01b52d3ca89efe5679e))
* **radio:** keep coaching controls through a transient poll failure ([#1030](https://github.com/jegr78/gt-racing-broadcast/issues/1030)) ([6dbebc2](https://github.com/jegr78/gt-racing-broadcast/commit/6dbebc2985ae628147ec346a2c82c4d64b0f2ec7))
* **radio:** keep playback open while a message's text is held ([#1056](https://github.com/jegr78/gt-racing-broadcast/issues/1056)) ([c8ec93a](https://github.com/jegr78/gt-racing-broadcast/commit/c8ec93a3713a1c087e58dafae3066a7cca13172c))
* **radio:** let voice model downloads finish on a slow host ([#1050](https://github.com/jegr78/gt-racing-broadcast/issues/1050)) ([abc3575](https://github.com/jegr78/gt-racing-broadcast/commit/abc357545f8473088fea32cc147840c015e6a0d6))
* **radio:** name the position when asked, in every session ([#1086](https://github.com/jegr78/gt-racing-broadcast/issues/1086)) ([fd971a2](https://github.com/jegr78/gt-racing-broadcast/commit/fd971a209e3c6fab3b3355e0680b9ce476ee40ba))
* **radio:** open the interview answer window when the question ends ([#1096](https://github.com/jegr78/gt-racing-broadcast/issues/1096)) ([f91e5df](https://github.com/jegr78/gt-racing-broadcast/commit/f91e5df4c0b85e8ff2da4e9752d3b21355e1b56f)), closes [#1095](https://github.com/jegr78/gt-racing-broadcast/issues/1095)
* **radio:** recognise the session interview from real speech ([#1102](https://github.com/jegr78/gt-racing-broadcast/issues/1102)) ([dc7ebab](https://github.com/jegr78/gt-racing-broadcast/commit/dc7ebabe8940a1a63bec4516d7b30b63f9c5ee76))
* **radio:** resolve lifecycle, platform and access review findings ([#997](https://github.com/jegr78/gt-racing-broadcast/issues/997)) ([d79bb66](https://github.com/jegr78/gt-racing-broadcast/commit/d79bb665ee79f7ad93b0d2eb44be90bc8cfb921a))
* **radio:** save driver identities as Console writes them and show the relay's reason ([#1021](https://github.com/jegr78/gt-racing-broadcast/issues/1021)) ([09714ea](https://github.com/jegr78/gt-racing-broadcast/commit/09714eaac8d40e9a83c034723c1046ba88102630))
* **radio:** settle the position and unify the lap and status calls ([#1075](https://github.com/jegr78/gt-racing-broadcast/issues/1075)) ([a4c4bb0](https://github.com/jegr78/gt-racing-broadcast/commit/a4c4bb01023f8efd69fe9b1cefe7bfe404e19695))
* **relay:** bound cover workers and E2E resource ownership ([#1006](https://github.com/jegr78/gt-racing-broadcast/issues/1006)) ([58f0c48](https://github.com/jegr78/gt-racing-broadcast/commit/58f0c4830d971d2dcebc18a9ad8dfb8ff3c8143f))
* **relay:** preserve live feeds and harden control and startup boundaries ([#1090](https://github.com/jegr78/gt-racing-broadcast/issues/1090)) ([c4826f9](https://github.com/jegr78/gt-racing-broadcast/commit/c4826f905eaad1d0d8b4d9154df503c29adfe1a0))
* **relay:** warn about old cookies only when a YouTube feed needs them ([#1093](https://github.com/jegr78/gt-racing-broadcast/issues/1093)) ([76e4fad](https://github.com/jegr78/gt-racing-broadcast/commit/76e4fad3e87cc5c298b7135ff809dcf23c145388)), closes [#1091](https://github.com/jegr78/gt-racing-broadcast/issues/1091)
* **telemetry:** log when a counted lap matches no track layout ([#1016](https://github.com/jegr78/gt-racing-broadcast/issues/1016)) ([5ac442d](https://github.com/jegr78/gt-racing-broadcast/commit/5ac442d575de359b74b6ddccd3d7297d49aa1c12))
* **telemetry:** set the track per GT7 session, not per recording ([#1018](https://github.com/jegr78/gt-racing-broadcast/issues/1018)) ([70b15aa](https://github.com/jegr78/gt-racing-broadcast/commit/70b15aa236c7bb8ec7de052ec8490335bf1cb374))
* **tools:** find winget tools whose PATH alias an upgrade dropped ([#1013](https://github.com/jegr78/gt-racing-broadcast/issues/1013)) ([1a9430d](https://github.com/jegr78/gt-racing-broadcast/commit/1a9430d14b43d5d3fd70e16d09cbc85329f8e4e3))
* **update:** keep newer previews ahead of older releases ([#1069](https://github.com/jegr78/gt-racing-broadcast/issues/1069)) ([4987ede](https://github.com/jegr78/gt-racing-broadcast/commit/4987ede007a58f2b2b762a40b7ec3cf844fff8a7))
* **update:** retry a transient download error, report a failed one ([#1100](https://github.com/jegr78/gt-racing-broadcast/issues/1100)) ([aa9013e](https://github.com/jegr78/gt-racing-broadcast/commit/aa9013ebb8c44974dbad9165924d4d3e62f1f9e3))

## [1.14.1](https://github.com/jegr78/gt-racing-broadcast/compare/v1.14.0...v1.14.1) (2026-10-24)


### Bug Fixes

* **ui:** keep the Control Center stoppable after an in-place update ([#987](https://github.com/jegr78/gt-racing-broadcast/issues/987)) ([4e47212](https://github.com/jegr78/gt-racing-broadcast/commit/4e47212ba789fbf6a243df436bbd83b791dfb8ef))

## [1.14.0](https://github.com/jegr78/gt-racing-broadcast/compare/v1.13.0...v1.14.0) (2026-10-24)


### Features

* **assets:** show the league alias for internal graphics on the Director Panel and Companion ([#959](https://github.com/jegr78/gt-racing-broadcast/issues/959)) ([d5c6bd2](https://github.com/jegr78/gt-racing-broadcast/commit/d5c6bd20e0aff036f85dbb6f5100ed43c239b906))
* **assets:** support optional Sheet aliases across broadcast controls ([#942](https://github.com/jegr78/gt-racing-broadcast/issues/942)) ([051e486](https://github.com/jegr78/gt-racing-broadcast/commit/051e486ee11ad84fc5949dcaac745f62a79c81b1))
* **audience:** connect Twitch output viewers and subscription goals ([#946](https://github.com/jegr78/gt-racing-broadcast/issues/946)) ([5463c31](https://github.com/jegr78/gt-racing-broadcast/commit/5463c31145a60af752aae37586b77323a4cf3ddc))
* **audience:** connect YouTube output metrics to shared widgets ([#943](https://github.com/jegr78/gt-racing-broadcast/issues/943)) ([20d4153](https://github.com/jegr78/gt-racing-broadcast/commit/20d415367630c17bc1ab7c9026994d57df59c5f6))
* **audience:** recover Twitch authorization automatically wherever possible ([#961](https://github.com/jegr78/gt-racing-broadcast/issues/961)) ([d41bf1e](https://github.com/jegr78/gt-racing-broadcast/commit/d41bf1e66859f58dc57f34bee59d3d6004680078))
* **audience:** YouTube connection can follow the Sheet channel's live broadcast ([#985](https://github.com/jegr78/gt-racing-broadcast/issues/985)) ([614226e](https://github.com/jegr78/gt-racing-broadcast/commit/614226e05f5bd854b69f16d18e5622286ab246b3))
* **engineer:** best-lap reference, shared pin, fuel time left and N/A on the Race Engineer desk ([#964](https://github.com/jegr78/gt-racing-broadcast/issues/964)) ([099d970](https://github.com/jegr78/gt-racing-broadcast/commit/099d9703731087c6dd34efb77caa4350a6202554))
* **hud:** auto-fit the round title to its slot ([#945](https://github.com/jegr78/gt-racing-broadcast/issues/945)) ([d2853dc](https://github.com/jegr78/gt-racing-broadcast/commit/d2853dc15aa5acb22d35c0e7385f794bbdfd6019))
* **intermission:** add live controls and starter layouts ([#939](https://github.com/jegr78/gt-racing-broadcast/issues/939)) ([e388db2](https://github.com/jegr78/gt-racing-broadcast/commit/e388db25b0bfcaa1e01ada907c05cb6f11adb5c6))
* **intermission:** add scene layouts for Endurance and Solo ([#937](https://github.com/jegr78/gt-racing-broadcast/issues/937)) ([35496fc](https://github.com/jegr78/gt-racing-broadcast/commit/35496fc796a30cd36926e6826c4707b36cac275a))
* **overlay:** offer max/min auto-fit on every builder text box ([#960](https://github.com/jegr78/gt-racing-broadcast/issues/960)) ([624a30e](https://github.com/jegr78/gt-racing-broadcast/commit/624a30ec64ad0efb39b1b4954176b592b43354cc))
* **overlays:** share manual audience counters and goals across scenes ([#941](https://github.com/jegr78/gt-racing-broadcast/issues/941)) ([17e8d6f](https://github.com/jegr78/gt-racing-broadcast/commit/17e8d6f0ae31425014c68094a6bf2f0b06fbbeb0))
* **splitscreen:** add independent feed and HUD layouts ([#940](https://github.com/jegr78/gt-racing-broadcast/issues/940)) ([d585e00](https://github.com/jegr78/gt-racing-broadcast/commit/d585e00318817b8121716d0c81a6acca2e0b47d8))


### Bug Fixes

* **assets:** survive concurrent readers and Sheet hiccups when refreshing assets ([#951](https://github.com/jegr78/gt-racing-broadcast/issues/951)) ([84c6e97](https://github.com/jegr78/gt-racing-broadcast/commit/84c6e975d380f08cba22356a509afdad82ecb961))
* **audience:** keep provider metrics live through token rollover and surface setup errors ([#950](https://github.com/jegr78/gt-racing-broadcast/issues/950)) ([baf14e1](https://github.com/jegr78/gt-racing-broadcast/commit/baf14e119fee411de185b2d106fc171ef7cac581))
* **audience:** show rounded subscriber counts without the approx marker ([#966](https://github.com/jegr78/gt-racing-broadcast/issues/966)) ([4aaecf1](https://github.com/jegr78/gt-racing-broadcast/commit/4aaecf1df9dcafc8ca9e40ce446546abaab8c4ef))
* **engineer:** average fuel over every completed lap, pit laps by burned fuel ([#968](https://github.com/jegr78/gt-racing-broadcast/issues/968)) ([83616c1](https://github.com/jegr78/gt-racing-broadcast/commit/83616c14fe3124d10621c42388f11e8031b03cb2))
* **obs:** stop reloading every relay browser source when its scene becomes active ([#958](https://github.com/jegr78/gt-racing-broadcast/issues/958)) ([2b14570](https://github.com/jegr78/gt-racing-broadcast/commit/2b1457065827dfc99e412e68c26e9ce9d3177ae4))
* **preflight:** read real page-file use on Windows, not the commit charge ([#962](https://github.com/jegr78/gt-racing-broadcast/issues/962)) ([25b726e](https://github.com/jegr78/gt-racing-broadcast/commit/25b726eb8461ce09618d11b97e42bb0f4837f4a4))
* **relay:** show the version badge with a single v ([#947](https://github.com/jegr78/gt-racing-broadcast/issues/947)) ([59a4369](https://github.com/jegr78/gt-racing-broadcast/commit/59a436922c2984bb06b75ecd694d17dc6b7c7be0))
* resolve open CodeQL quality alerts ([#948](https://github.com/jegr78/gt-racing-broadcast/issues/948)) ([8d3e914](https://github.com/jegr78/gt-racing-broadcast/commit/8d3e91401d89f0b711d6e5a0051b61b4267d92c3))
* **splitscreen:** keep scene layouts applied and the HUD live across handovers ([#949](https://github.com/jegr78/gt-racing-broadcast/issues/949)) ([933a706](https://github.com/jegr78/gt-racing-broadcast/commit/933a706d83da15dc87b807e17c9a0dac772882fb))
* **telemetry:** pick the layout the lap actually drove among close candidates ([#967](https://github.com/jegr78/gt-racing-broadcast/issues/967)) ([5a59d06](https://github.com/jegr78/gt-racing-broadcast/commit/5a59d06fc2ccc6d287fa69ba580c0814313bb468))

## [1.13.0](https://github.com/jegr78/gt-racing-broadcast/compare/v1.12.1...v1.13.0) (2026-10-18)


### Features

* choose recordings for telemetry lap comparison ([#845](https://github.com/jegr78/gt-racing-broadcast/issues/845)) ([d57d8c0](https://github.com/jegr78/gt-racing-broadcast/commit/d57d8c0cc176c3c14a22e991188618c08f8922d1))
* **console:** add Race Engineer roles and reference access grants ([#839](https://github.com/jegr78/gt-racing-broadcast/issues/839)) ([74921cd](https://github.com/jegr78/gt-racing-broadcast/commit/74921cdeaabdc7afe399dddfa8160145780294cf))
* **console:** add the live Race Engineer analysis desk ([#842](https://github.com/jegr78/gt-racing-broadcast/issues/842)) ([f3f1551](https://github.com/jegr78/gt-racing-broadcast/commit/f3f1551faa38a7b947865535750c4dc90993fe15)), closes [#826](https://github.com/jegr78/gt-racing-broadcast/issues/826)
* **console:** Engineer desk layout with track map up top and average fuel per lap ([#903](https://github.com/jegr78/gt-racing-broadcast/issues/903)) ([efb3234](https://github.com/jegr78/gt-racing-broadcast/commit/efb32344b1282ef587e789f38674d21e846cfce9))
* **console:** estimate the laps left on the Engineer fuel tile ([#915](https://github.com/jegr78/gt-racing-broadcast/issues/915)) ([86f0797](https://github.com/jegr78/gt-racing-broadcast/commit/86f079764e8344420abcbf5b66b813a1137859f2))
* **console:** expose authorized Race Engineer analysis endpoints ([#841](https://github.com/jegr78/gt-racing-broadcast/issues/841)) ([07f3407](https://github.com/jegr78/gt-racing-broadcast/commit/07f34077dd49d43c8af64a35565222cd09c38348)), closes [#825](https://github.com/jegr78/gt-racing-broadcast/issues/825)
* **console:** live delta trend, lap-by-lap reference and input trace on the Engineer desk ([#881](https://github.com/jegr78/gt-racing-broadcast/issues/881)) ([58b5653](https://github.com/jegr78/gt-racing-broadcast/commit/58b565333b44c18ae65f775c1594f9b944c9616a))
* **console:** live shift points on the Engineer desk ([#904](https://github.com/jegr78/gt-racing-broadcast/issues/904)) ([b9bd566](https://github.com/jegr78/gt-racing-broadcast/commit/b9bd566d25702a44252eb45d7a23db6724529805))
* **console:** show the OBS program still on the Race Engineer desk ([#875](https://github.com/jegr78/gt-racing-broadcast/issues/875)) ([0332194](https://github.com/jegr78/gt-racing-broadcast/commit/0332194b549a4620edb53a75a65849631f115090))
* **relay:** cover a feed with its own still while OBS (re)opens it ([#921](https://github.com/jegr78/gt-racing-broadcast/issues/921)) ([cecd0b5](https://github.com/jegr78/gt-racing-broadcast/commit/cecd0b5f70c04e2dd06706c20fe7cb411e2172a1))
* **relay:** flag ultra-low-latency feeds in the Director Panel ([#920](https://github.com/jegr78/gt-racing-broadcast/issues/920)) ([97fcb0e](https://github.com/jegr78/gt-racing-broadcast/commit/97fcb0e752f9dc92637104072773f35cc2f6b8cb))
* **relay:** freeze a stalling on-air feed under its cover ([#922](https://github.com/jegr78/gt-racing-broadcast/issues/922)) ([e1491db](https://github.com/jegr78/gt-racing-broadcast/commit/e1491db53033f5dcdcab2f17f772225270035056))
* reorganize the Race Engineer desk for live analysis ([#859](https://github.com/jegr78/gt-racing-broadcast/issues/859)) ([dae4dd8](https://github.com/jegr78/gt-racing-broadcast/commit/dae4dd873281d7fe300e64fac2a25a44b018c0dd))
* replay recordings through an isolated Engineer desk ([#860](https://github.com/jegr78/gt-racing-broadcast/issues/860)) ([d1fd160](https://github.com/jegr78/gt-racing-broadcast/commit/d1fd1607e99d1b2da1889026852ec2dcfba3ac47))
* show measured GT7 race and lap-line position ([#862](https://github.com/jegr78/gt-racing-broadcast/issues/862)) ([11d8611](https://github.com/jegr78/gt-racing-broadcast/commit/11d861170f051eb71298b266b5b2ce3dae33557c))
* **telemetry:** add editable session context and notes ([#827](https://github.com/jegr78/gt-racing-broadcast/issues/827)) ([e71051d](https://github.com/jegr78/gt-racing-broadcast/commit/e71051d579d70f4430a567bc006b3799c35d008d))
* **telemetry:** add optional AI analysis Control Center workflow ([#838](https://github.com/jegr78/gt-racing-broadcast/issues/838)) ([2768dda](https://github.com/jegr78/gt-racing-broadcast/commit/2768dda8ac75442722d89f9531a47434340b5b9d)), closes [#821](https://github.com/jegr78/gt-racing-broadcast/issues/821)
* **telemetry:** add reviewed corners, larger sectors and a shared track editor ([#831](https://github.com/jegr78/gt-racing-broadcast/issues/831)) ([36f2f52](https://github.com/jegr78/gt-racing-broadcast/commit/36f2f52e2ee246057b5cc8890f2b37e0912c66ea))
* **telemetry:** add subscription CLI agent adapters ([#833](https://github.com/jegr78/gt-racing-broadcast/issues/833)) ([e7ac632](https://github.com/jegr78/gt-racing-broadcast/commit/e7ac632e9b94a8b96c4caea0b3ecab97735520ef))
* **telemetry:** add vehicle shift references and recorded upshift comparisons ([#832](https://github.com/jegr78/gt-racing-broadcast/issues/832)) ([2c9c08c](https://github.com/jegr78/gt-racing-broadcast/commit/2c9c08c57d8897bc72e63115458bbc80f19b7e4c))
* **telemetry:** add visual driver reports and numbered track maps ([#895](https://github.com/jegr78/gt-racing-broadcast/issues/895)) ([49358bc](https://github.com/jegr78/gt-racing-broadcast/commit/49358bcb26b218f1a59918430d08ae378b37fa08))
* **telemetry:** build AI analysis packages and evidence templates ([#834](https://github.com/jegr78/gt-racing-broadcast/issues/834)) ([5138c0b](https://github.com/jegr78/gt-racing-broadcast/commit/5138c0b1e6ee15917c7d2d5a6fa5bbf992e8a543))
* **telemetry:** expose recorded channels and raw time detail ([#828](https://github.com/jegr78/gt-racing-broadcast/issues/828)) ([eea9d8f](https://github.com/jegr78/gt-racing-broadcast/commit/eea9d8f19e7b2020c9e488b6f27767c5072b2b60))
* **telemetry:** GT7 telemetry recording, track recognition and lap analysis ([#785](https://github.com/jegr78/gt-racing-broadcast/issues/785)) ([#802](https://github.com/jegr78/gt-racing-broadcast/issues/802)) ([a2f64e1](https://github.com/jegr78/gt-racing-broadcast/commit/a2f64e13eb55900d15f8b24fd67157f29715a1b8))
* **telemetry:** move archive analysis into a dedicated local workspace ([#888](https://github.com/jegr78/gt-racing-broadcast/issues/888)) ([da494f2](https://github.com/jegr78/gt-racing-broadcast/commit/da494f2a376c97accefb37a86828884e12d90e7f)), closes [#887](https://github.com/jegr78/gt-racing-broadcast/issues/887)
* **telemetry:** prepare bounded shared Race Engineer live analysis ([#840](https://github.com/jegr78/gt-racing-broadcast/issues/840)) ([c1d3419](https://github.com/jegr78/gt-racing-broadcast/commit/c1d3419e9b345efd0a2caefc5367befff928beb5)), closes [#824](https://github.com/jegr78/gt-racing-broadcast/issues/824)
* **telemetry:** prepare track definitions before recording ([#912](https://github.com/jegr78/gt-racing-broadcast/issues/912)) ([cd3a365](https://github.com/jegr78/gt-racing-broadcast/commit/cd3a3653a094e8055f0c8a8de115ad48638d68b6))
* **telemetry:** replay recordings through the running relay ([#866](https://github.com/jegr78/gt-racing-broadcast/issues/866)) ([76b6f63](https://github.com/jegr78/gt-racing-broadcast/commit/76b6f6371c811778eb87b401805a9d82678d92ba))
* **telemetry:** run explicitly confirmed AI analysis jobs ([#836](https://github.com/jegr78/gt-racing-broadcast/issues/836)) ([6293d6f](https://github.com/jegr78/gt-racing-broadcast/commit/6293d6fbd018fcaf051783334d7b4b7651c51556))
* **telemetry:** validate and retain AI analysis reports ([#837](https://github.com/jegr78/gt-racing-broadcast/issues/837)) ([c73266b](https://github.com/jegr78/gt-racing-broadcast/commit/c73266b11b6f1e1c4ca2aa5b12af8abe3c6ac833))
* **ui:** delete a telemetry recording from the Telemetry view ([#808](https://github.com/jegr78/gt-racing-broadcast/issues/808)) ([f1841d0](https://github.com/jegr78/gt-racing-broadcast/commit/f1841d03ca45518044bdc5bf4014ebac9920a7d4))


### Bug Fixes

* address v1.13 release review findings ([#927](https://github.com/jegr78/gt-racing-broadcast/issues/927)) ([59ec754](https://github.com/jegr78/gt-racing-broadcast/commit/59ec754dccfdc7ad97c205448846036e0164a179))
* **ai:** clarify telemetry setup and fix full-session analysis failures ([#876](https://github.com/jegr78/gt-racing-broadcast/issues/876)) ([9cec7cf](https://github.com/jegr78/gt-racing-broadcast/commit/9cec7cf9a2264b554b3e2b7964190c56313a99cf))
* **ai:** make analysis execution and feedback reliable ([#892](https://github.com/jegr78/gt-racing-broadcast/issues/892)) ([6909e51](https://github.com/jegr78/gt-racing-broadcast/commit/6909e512458826136ac830ff8d73e6e154cba1c3))
* **ai:** show a finished run's own result instead of the previous report ([#886](https://github.com/jegr78/gt-racing-broadcast/issues/886)) ([63bf0f4](https://github.com/jegr78/gt-racing-broadcast/commit/63bf0f48331bee63d5609da9cb74a6f956de2187)), closes [#885](https://github.com/jegr78/gt-racing-broadcast/issues/885)
* align Engineer replay output with GT7 lap times and the comparable pool ([#868](https://github.com/jegr78/gt-racing-broadcast/issues/868)) ([7b99103](https://github.com/jegr78/gt-racing-broadcast/commit/7b99103f3d2ec45c23d7d6a8afc38986419efbc7))
* clarify Engineer analysis values and sector displays ([#863](https://github.com/jegr78/gt-racing-broadcast/issues/863)) ([062e7a5](https://github.com/jegr78/gt-racing-broadcast/commit/062e7a5a66bee4331765461b2cc6e5b4dd9affbf))
* clarify Engineer selections and show the live car position ([#861](https://github.com/jegr78/gt-racing-broadcast/issues/861)) ([4da667b](https://github.com/jegr78/gt-racing-broadcast/commit/4da667b44588c832ff1fab91e40bd593f00575fd))
* **console:** align the Engineer desk with approved layout A ([#864](https://github.com/jegr78/gt-racing-broadcast/issues/864)) ([7ecf172](https://github.com/jegr78/gt-racing-broadcast/commit/7ecf1726c6abc400d567a02933e572c32a750783))
* **director:** make the preview HIDE actually hide and stop polling ([#874](https://github.com/jegr78/gt-racing-broadcast/issues/874)) ([7884491](https://github.com/jegr78/gt-racing-broadcast/commit/788449179cc22dc7216c4b15dacc2a23feb496e9))
* **engineer:** format lap and sector times consistently ([#928](https://github.com/jegr78/gt-racing-broadcast/issues/928)) ([d033041](https://github.com/jegr78/gt-racing-broadcast/commit/d033041bdee83547a8cc0646efb0e54738d1b39a))
* harden release inputs and retire cloud provisioning ([#849](https://github.com/jegr78/gt-racing-broadcast/issues/849)) ([6c7bf95](https://github.com/jegr78/gt-racing-broadcast/commit/6c7bf957938cc21b96b28c769923b7829565128e))
* **health:** report network rates in bits per second ([#925](https://github.com/jegr78/gt-racing-broadcast/issues/925)) ([9eaa2bc](https://github.com/jegr78/gt-racing-broadcast/commit/9eaa2bce2ed45fdc8f823a25749365b228f6a22b))
* **hud:** fit right-aligned team names to their slots ([#909](https://github.com/jegr78/gt-racing-broadcast/issues/909)) ([72ba73c](https://github.com/jegr78/gt-racing-broadcast/commit/72ba73c54de07e8119f9e75af7c828bb3d2d91cc))
* **hud:** keep the hidden telemetry REPLAY badge off screen ([#914](https://github.com/jegr78/gt-racing-broadcast/issues/914)) ([959c73a](https://github.com/jegr78/gt-racing-broadcast/commit/959c73adbfb2fcbc8bb3c7614687a68bdca36aaf))
* invalidate replaced Race Engineer definitions ([#848](https://github.com/jegr78/gt-racing-broadcast/issues/848)) ([1389d91](https://github.com/jegr78/gt-racing-broadcast/commit/1389d91deeffbfaa255b5319784cc82d279b07d6))
* keep live Engineer comparisons available while refreshing ([#858](https://github.com/jegr78/gt-racing-broadcast/issues/858)) ([5e369c2](https://github.com/jegr78/gt-racing-broadcast/commit/5e369c285665cec097758d0041db0285b407913a))
* **media:** do not read the Internal checkbox as a clip link ([#900](https://github.com/jegr78/gt-racing-broadcast/issues/900)) ([cf02be3](https://github.com/jegr78/gt-racing-broadcast/commit/cf02be344c30ba5d95d609b11f2aa9e8347ed2e7))
* **obs:** scale the Standby thumbnail and the Intro/Outro/Trailer clips to the canvas ([#872](https://github.com/jegr78/gt-racing-broadcast/issues/872)) ([c7c72c7](https://github.com/jegr78/gt-racing-broadcast/commit/c7c72c774bf327a74711a437ff60f9150ee139b1)), closes [#871](https://github.com/jegr78/gt-racing-broadcast/issues/871)
* **profile:** prefill DISCORD_WEBHOOK_URL in new solo profiles ([#873](https://github.com/jegr78/gt-racing-broadcast/issues/873)) ([c998de5](https://github.com/jegr78/gt-racing-broadcast/commit/c998de5fdbc384e2fbd3dc61b2766bbc0b39f007))
* **relay:** signal hold follow-ups from the final review ([#924](https://github.com/jegr78/gt-racing-broadcast/issues/924)) ([f18a489](https://github.com/jegr78/gt-racing-broadcast/commit/f18a489f499d54a64f69b2e38ff833cd5ecef47a))
* **report:** count feed problems only while a feed is on program ([#926](https://github.com/jegr78/gt-racing-broadcast/issues/926)) ([6d8e4fc](https://github.com/jegr78/gt-racing-broadcast/commit/6d8e4fc94524b3a3a69dce711a08eeb69970d119))
* **report:** honor on-air session edges in uptime and header ([#911](https://github.com/jegr78/gt-racing-broadcast/issues/911)) ([f498e16](https://github.com/jegr78/gt-racing-broadcast/commit/f498e163f9eb9212670de2ca7043508f0afed183))
* **speedtest:** decode the Ookla CLI output as UTF-8 ([#870](https://github.com/jegr78/gt-racing-broadcast/issues/870)) ([0008020](https://github.com/jegr78/gt-racing-broadcast/commit/00080203abe4c79db531eeb58348330b95890ef5)), closes [#869](https://github.com/jegr78/gt-racing-broadcast/issues/869)
* **telemetry:** exclude laps with missing start coverage ([#910](https://github.com/jegr78/gt-racing-broadcast/issues/910)) ([df0e208](https://github.com/jegr78/gt-racing-broadcast/commit/df0e2085b9eafaf830e1ae480d7e49c3cf8ad3a3))
* **telemetry:** preserve live identity in recorded analysis ([#843](https://github.com/jegr78/gt-racing-broadcast/issues/843)) ([10f7faf](https://github.com/jegr78/gt-racing-broadcast/commit/10f7faf93ae9cd25442b0ca3001344507d60ea69)), closes [#825](https://github.com/jegr78/gt-racing-broadcast/issues/825)
* **telemetry:** reconcile lap timing and distinguish capture quality ([#815](https://github.com/jegr78/gt-racing-broadcast/issues/815)) ([ed7f7af](https://github.com/jegr78/gt-racing-broadcast/commit/ed7f7afc8df3e11de4a00d0bc55d2b3c2b7a7ac4))
* **telemetry:** seed the track editor from a lap that starts at start/finish ([#898](https://github.com/jegr78/gt-racing-broadcast/issues/898)) ([12be07c](https://github.com/jegr78/gt-racing-broadcast/commit/12be07c917d920338ba1dd3d3a7ecc8135df903e))
* **test:** measure the Engineer layout after analysis settles ([#884](https://github.com/jegr78/gt-racing-broadcast/issues/884)) ([f22c235](https://github.com/jegr78/gt-racing-broadcast/commit/f22c23525d1d20d5a3f0cc5430c67c85b303a99e))
* **test:** wait for the Engineer crew save round trip ([#883](https://github.com/jegr78/gt-racing-broadcast/issues/883)) ([ec2df76](https://github.com/jegr78/gt-racing-broadcast/commit/ec2df763293b4c99730b8be9d4bffcf7d852850a))
* **tools:** isolate synthetic relay ports and stop owned process trees ([#908](https://github.com/jegr78/gt-racing-broadcast/issues/908)) ([95b5ca2](https://github.com/jegr78/gt-racing-broadcast/commit/95b5ca2c5fa499a67a8743a7d1e8ce14cabd8bfa))
* **tools:** use explicit UTF-8 for maintainer text files ([#882](https://github.com/jegr78/gt-racing-broadcast/issues/882)) ([4a19a62](https://github.com/jegr78/gt-racing-broadcast/commit/4a19a62d4f9040f5a629d1cd2fb7386ac32ade4b))
* **ui:** make the Telemetry view readable and show the report's figures ([#806](https://github.com/jegr78/gt-racing-broadcast/issues/806)) ([e1073d0](https://github.com/jegr78/gt-racing-broadcast/commit/e1073d022cd86524fc544be5afedc6f85f82c9e9))
* wait for OBS process exit before restarting ([#844](https://github.com/jegr78/gt-racing-broadcast/issues/844)) ([cfd5754](https://github.com/jegr78/gt-racing-broadcast/commit/cfd5754d3743a3dcbeef6312b58ef77134d10291))

## [1.12.1](https://github.com/jegr78/gt-racing-broadcast/compare/v1.12.0...v1.12.1) (2026-10-08)


### Bug Fixes

* **relay:** keep a solo relay healthy with automatic feed arming ([#792](https://github.com/jegr78/gt-racing-broadcast/issues/792)) ([21b3324](https://github.com/jegr78/gt-racing-broadcast/commit/21b3324384681c1b446a89f6bf19a2f8693e942e))
* **relay:** keep the heartbeat running after a failing tick ([#794](https://github.com/jegr78/gt-racing-broadcast/issues/794)) ([2663709](https://github.com/jegr78/gt-racing-broadcast/commit/2663709ba3cf20feeb5ed527c339909e0b94252d)), closes [#793](https://github.com/jegr78/gt-racing-broadcast/issues/793)
* **relay:** skip the auto-cover tick in solo mode ([#796](https://github.com/jegr78/gt-racing-broadcast/issues/796)) ([0c7fb9d](https://github.com/jegr78/gt-racing-broadcast/commit/0c7fb9d496fd3c29e635543c55b9d783fba6eea4)), closes [#795](https://github.com/jegr78/gt-racing-broadcast/issues/795)

## [1.12.0](https://github.com/jegr78/gt-racing-broadcast/compare/v1.11.0...v1.12.0) (2026-10-07)


### Features

* **console:** graphic tiles with preview and take on the crew pages ([#756](https://github.com/jegr78/gt-racing-broadcast/issues/756)) ([1a647dd](https://github.com/jegr78/gt-racing-broadcast/commit/1a647dd57803de66b5e599c0ab80aca94a6830fb))
* **console:** shared tab bar and live strip for the cockpit and the Race Control desk ([#754](https://github.com/jegr78/gt-racing-broadcast/issues/754)) ([2669b41](https://github.com/jegr78/gt-racing-broadcast/commit/2669b412e64e58a110ae676060ce7db3493c086f))
* **e2e:** add an automated visual acceptance run for the four operator UIs ([#775](https://github.com/jegr78/gt-racing-broadcast/issues/775)) ([22eeeaa](https://github.com/jegr78/gt-racing-broadcast/commit/22eeeaa31110c2def6eafd18dbb148a442296149))
* **fonts:** add a forced restore of the bundled overlay fonts ([#762](https://github.com/jegr78/gt-racing-broadcast/issues/762)) ([38a979c](https://github.com/jegr78/gt-racing-broadcast/commit/38a979c9ca036a99656a3773a61c3b93447c68db))
* **graphics:** crew graphic requests and a live take mode per role ([#758](https://github.com/jegr78/gt-racing-broadcast/issues/758)) ([da89bec](https://github.com/jegr78/gt-racing-broadcast/commit/da89bec5659db6cbae2dbc1acc243e7b09e32c9e))
* **graphics:** offer only the flag graphics the Sheet links, add Checkered ([#784](https://github.com/jegr78/gt-racing-broadcast/issues/784)) ([5ac67c0](https://github.com/jegr78/gt-racing-broadcast/commit/5ac67c05b06b2d1ffcb8a33480c383e8a7de7ca4))
* **hud:** rotating steering wheel from GT7 telemetry ([#716](https://github.com/jegr78/gt-racing-broadcast/issues/716)) ([891e587](https://github.com/jegr78/gt-racing-broadcast/commit/891e58701d70d9f33d325299e61d558c93631738))
* **obs:** show the driver's webcam in the solo POV Intermission scene ([#693](https://github.com/jegr78/gt-racing-broadcast/issues/693)) ([c0b40cb](https://github.com/jegr78/gt-racing-broadcast/commit/c0b40cb00aadf5e0fa1cc0c3d47fa3e99d3f20e5))
* **panel:** build the graphic buses from the relay's catalog ([#757](https://github.com/jegr78/gt-racing-broadcast/issues/757)) ([7a22420](https://github.com/jegr78/gt-racing-broadcast/commit/7a2242017fe4a041da155ee4a173731ce0efd2db))
* **panel:** fixed frame with topic navigation, live column ARM/NEXT and chat rail ([#728](https://github.com/jegr78/gt-racing-broadcast/issues/728)) ([#741](https://github.com/jegr78/gt-racing-broadcast/issues/741)) ([df2aca7](https://github.com/jegr78/gt-racing-broadcast/commit/df2aca7d7e328b82a88d686d59e5f77fb8213312))
* **panel:** keyboard shortcuts for NEXT and the scene macros, confirmed by a second press ([#731](https://github.com/jegr78/gt-racing-broadcast/issues/731)) ([#751](https://github.com/jegr78/gt-racing-broadcast/issues/751)) ([3626293](https://github.com/jegr78/gt-racing-broadcast/commit/362629352843125218aba67745c19b745795a484))
* **panel:** one macro per scene, solo macros and an emergency feed switch ([#729](https://github.com/jegr78/gt-racing-broadcast/issues/729)) ([#749](https://github.com/jegr78/gt-racing-broadcast/issues/749)) ([2f1169b](https://github.com/jegr78/gt-racing-broadcast/commit/2f1169b056e943702bb708f033d19a00e8175289))
* **relay:** crew graphic takes for commentators and Race Control ([#752](https://github.com/jegr78/gt-racing-broadcast/issues/752)) ([22abc40](https://github.com/jegr78/gt-racing-broadcast/commit/22abc401b05a4cd770c3ef20d7f70cf1fbd267fd))
* **relay:** log why each GT7 lap did or did not become the delta reference ([#687](https://github.com/jegr78/gt-racing-broadcast/issues/687)) ([22fa79b](https://github.com/jegr78/gt-racing-broadcast/commit/22fa79b3bdd78e2d49d0a80baf1499b3480c0cb1))
* **relay:** NEXT with the armed transition, emergency take, handover data and solo tiles ([#730](https://github.com/jegr78/gt-racing-broadcast/issues/730)) ([#750](https://github.com/jegr78/gt-racing-broadcast/issues/750)) ([3ca1734](https://github.com/jegr78/gt-racing-broadcast/commit/3ca1734a622cdee78c6f5638664b16f8054f2ba5))
* **relay:** show or hide the HUD telemetry block from the panel and Companion ([#696](https://github.com/jegr78/gt-racing-broadcast/issues/696)) ([d66c947](https://github.com/jegr78/gt-racing-broadcast/commit/d66c947e6cddb7396b9c620c67ec3dadd691f085))
* **telemetry:** name the GT7 car in the HUD and the Director Panel ([#715](https://github.com/jegr78/gt-racing-broadcast/issues/715)) ([20e229a](https://github.com/jegr78/gt-racing-broadcast/commit/20e229af1b8db0fd6e9c1d710d04f46c0100fcbb))
* **telemetry:** request the extended GT7 packet format ([#714](https://github.com/jegr78/gt-racing-broadcast/issues/714)) ([5f1d78b](https://github.com/jegr78/gt-racing-broadcast/commit/5f1d78b56fa993d1d5e2990ae11e6c14d5d9ec2a))
* **ui:** cascade the overlay builder canvas like the live overlay ([#692](https://github.com/jegr78/gt-racing-broadcast/issues/692)) ([e05fd14](https://github.com/jegr78/gt-racing-broadcast/commit/e05fd14c7dc09c17c0ca66a72322f053b68016b9))
* **ui:** show the stream chat and telemetry block in the overlay builder ([#689](https://github.com/jegr78/gt-racing-broadcast/issues/689)) ([908d6ac](https://github.com/jegr78/gt-racing-broadcast/commit/908d6ac6f49369f3a6648a587c5ac78633efa1a3))


### Bug Fixes

* **cli:** treat --help after a subcommand as a help request ([#682](https://github.com/jegr78/gt-racing-broadcast/issues/682)) ([6df052e](https://github.com/jegr78/gt-racing-broadcast/commit/6df052e80474979bd87f11746be47287dae72d1e))
* **cockpit:** keep the crew chat and the header usable below 820 px ([#742](https://github.com/jegr78/gt-racing-broadcast/issues/742)) ([d17c158](https://github.com/jegr78/gt-racing-broadcast/commit/d17c1580de8223230b8e3fcdcbf10fa8660337a4))
* **companion:** switch the graphics in the solo Program scene through the relay ([#706](https://github.com/jegr78/gt-racing-broadcast/issues/706)) ([#709](https://github.com/jegr78/gt-racing-broadcast/issues/709)) ([c3218d2](https://github.com/jegr78/gt-racing-broadcast/commit/c3218d2c495f485a7403ff20c5e30fa645ea30d0))
* **director:** collapse the empty Feeds column in the solo panel ([#700](https://github.com/jegr78/gt-racing-broadcast/issues/700)) ([#705](https://github.com/jegr78/gt-racing-broadcast/issues/705)) ([873cd85](https://github.com/jegr78/gt-racing-broadcast/commit/873cd85d09f9aea827f5635883848ebbedbbf301))
* **director:** target the solo Program scene with the pre-race and grid keys ([#701](https://github.com/jegr78/gt-racing-broadcast/issues/701)) ([#707](https://github.com/jegr78/gt-racing-broadcast/issues/707)) ([adba3df](https://github.com/jegr78/gt-racing-broadcast/commit/adba3dfbea1d9e8c68ad680810aa4251691519a0))
* **e2e:** record /next requests through an object so CodeQL sees them ([#731](https://github.com/jegr78/gt-racing-broadcast/issues/731)) ([#753](https://github.com/jegr78/gt-racing-broadcast/issues/753)) ([44d87ec](https://github.com/jegr78/gt-racing-broadcast/commit/44d87ecf9e95d89f2e06b942cf3cb90e4ee2da0f))
* **graphics:** log the take mode from the module's constants ([#758](https://github.com/jegr78/gt-racing-broadcast/issues/758)) ([#759](https://github.com/jegr78/gt-racing-broadcast/issues/759)) ([e21e46d](https://github.com/jegr78/gt-racing-broadcast/commit/e21e46dde2fed60f19500ada7190c9ed5d055bc0))
* **gt7:** decrypt discovery replies in the frozen binary ([#688](https://github.com/jegr78/gt-racing-broadcast/issues/688)) ([2c5fb1a](https://github.com/jegr78/gt-racing-broadcast/commit/2c5fb1a2c2a7823b54dd8c4260f1027e58753695)), closes [#680](https://github.com/jegr78/gt-racing-broadcast/issues/680)
* **hud:** draw the throttle/brake trace smoothly on a fixed time window ([#684](https://github.com/jegr78/gt-racing-broadcast/issues/684)) ([c065a3e](https://github.com/jegr78/gt-racing-broadcast/commit/c065a3ee0d7abc49daa732a8a90877ab7a522e87))
* **obs:** always reload the OBS pages on relay start ([#683](https://github.com/jegr78/gt-racing-broadcast/issues/683)) ([4aaa47c](https://github.com/jegr78/gt-racing-broadcast/commit/4aaa47cefb73d466c1cd0d5c66508c884c6c6adc))
* **obs:** send boundsType as the enum name so the box sync lands ([#691](https://github.com/jegr78/gt-racing-broadcast/issues/691)) ([04db97a](https://github.com/jegr78/gt-racing-broadcast/commit/04db97a7072b6e56d8a14b6f43bb156533b8d69f))
* **obs:** skip feed inputs a collection lacks when setting close_when_inactive ([#694](https://github.com/jegr78/gt-racing-broadcast/issues/694)) ([a97670a](https://github.com/jegr78/gt-racing-broadcast/commit/a97670a64d0f2cf49288bc2482a09d0b5587e98d)), closes [#678](https://github.com/jegr78/gt-racing-broadcast/issues/678)
* **obs:** stop the overlay box sync reading border-width as the width ([#695](https://github.com/jegr78/gt-racing-broadcast/issues/695)) ([52dcd60](https://github.com/jegr78/gt-racing-broadcast/commit/52dcd60ea3da0bd415b3fa8624682490075f3721))
* **obs:** switch flag graphics in the solo Program scene ([#704](https://github.com/jegr78/gt-racing-broadcast/issues/704)) ([b05f6f3](https://github.com/jegr78/gt-racing-broadcast/commit/b05f6f3441b702578c0b0e9ff518cfeef1758237))
* **overlay:** show or hide the solo webcam and tyres sources as the profile CSS says ([#771](https://github.com/jegr78/gt-racing-broadcast/issues/771)) ([fec41ef](https://github.com/jegr78/gt-racing-broadcast/commit/fec41effe54ed9aabda41ae65d434e0002c9a2e7))
* **panel:** hide the empty graphic request card ([#758](https://github.com/jegr78/gt-racing-broadcast/issues/758)) ([#760](https://github.com/jegr78/gt-racing-broadcast/issues/760)) ([cd9c86a](https://github.com/jegr78/gt-racing-broadcast/commit/cd9c86ac3a29e12b9b81fc0f543696525ab27162))
* **panel:** keep the OBS LED green with inputs OBS lacks and fit the header ([#763](https://github.com/jegr78/gt-racing-broadcast/issues/763)) ([69d46e5](https://github.com/jegr78/gt-racing-broadcast/commit/69d46e53f8d7bfc7f7d09db89b6d4144d7f53040))
* **profiles:** replace the league env on a profile switch instead of merging it ([#769](https://github.com/jegr78/gt-racing-broadcast/issues/769)) ([56223f7](https://github.com/jegr78/gt-racing-broadcast/commit/56223f75183fc30ddb0d33f0abc1679271b5f819))
* **relay:** clear a failed sheet sync once the webhook answers again ([#779](https://github.com/jegr78/gt-racing-broadcast/issues/779)) ([1189743](https://github.com/jegr78/gt-racing-broadcast/commit/118974311b07973addba9ddd567f34ef74f96d12))
* **relay:** keep the OBS commentary mic muted while the mic is in the local feed ([#725](https://github.com/jegr78/gt-racing-broadcast/issues/725)) ([f7bb431](https://github.com/jegr78/gt-racing-broadcast/commit/f7bb43122dcb1f3ed2718473dfc11a9ec7c70ce7))
* **relay:** make do_POST's last-part return explicit (CodeQL py/mixed-returns) ([#699](https://github.com/jegr78/gt-racing-broadcast/issues/699)) ([1f9e3d1](https://github.com/jegr78/gt-racing-broadcast/commit/1f9e3d1b32bf38b5c8cd08356800447326f38c49))
* **relay:** queue a browser's parallel requests instead of resetting them ([#765](https://github.com/jegr78/gt-racing-broadcast/issues/765)) ([6a35b3d](https://github.com/jegr78/gt-racing-broadcast/commit/6a35b3db43d3e69913a93a5caf28b7871bb88fe8))
* **relay:** read a rejected /console POST's body before closing ([#698](https://github.com/jegr78/gt-racing-broadcast/issues/698)) ([4d3b470](https://github.com/jegr78/gt-racing-broadcast/commit/4d3b470dc13a47b4f89fb626aa57a56cbbf7409c))
* **relay:** read the schedule through a solo-safe accessor ([#732](https://github.com/jegr78/gt-racing-broadcast/issues/732)) ([#737](https://github.com/jegr78/gt-racing-broadcast/issues/737)) ([e3fa404](https://github.com/jegr78/gt-racing-broadcast/commit/e3fa404addfe74e0815f7eed3f74df2503481b20))
* **relay:** ride out slow Apps Script phases and log every sheet push ([#770](https://github.com/jegr78/gt-racing-broadcast/issues/770)) ([70841ce](https://github.com/jegr78/gt-racing-broadcast/commit/70841ce446dd71d47f916dcc9823b7c41a98c7bd))
* **relay:** save Director Panel schedule and POV changes in the background ([#783](https://github.com/jegr78/gt-racing-broadcast/issues/783)) ([514de63](https://github.com/jegr78/gt-racing-broadcast/commit/514de63cd43c3a94187ca33f634ccd4a9e399626))
* **relay:** send panel sheet saves one at a time with a 30 s attempt ([#781](https://github.com/jegr78/gt-racing-broadcast/issues/781)) ([329d95f](https://github.com/jegr78/gt-racing-broadcast/commit/329d95facb7319e86acd003ea72e97177396ac15))
* **relay:** show and place Feed POV in the Program scene for solo ([#733](https://github.com/jegr78/gt-racing-broadcast/issues/733)) ([#738](https://github.com/jegr78/gt-racing-broadcast/issues/738)) ([02ebf4f](https://github.com/jegr78/gt-racing-broadcast/commit/02ebf4f2ea48664c219694f9360b10371ac58cde))
* **resources:** read Windows network load via iphlpapi instead of localized typeperf ([#722](https://github.com/jegr78/gt-racing-broadcast/issues/722)) ([#726](https://github.com/jegr78/gt-racing-broadcast/issues/726)) ([b597872](https://github.com/jegr78/gt-racing-broadcast/commit/b597872e44ff109e7b66caa1cfb275129d220492))
* **solo:** add Trailer, Solo Webcam and Solo Capture to the panel scenes ([#703](https://github.com/jegr78/gt-racing-broadcast/issues/703)) ([#710](https://github.com/jegr78/gt-racing-broadcast/issues/710)) ([090162e](https://github.com/jegr78/gt-racing-broadcast/commit/090162e0d1871e5ea6fb0bb17236be40cb9f09c0))
* **telemetry:** keep non-finite GT7 packet floats out of the HUD data ([#717](https://github.com/jegr78/gt-racing-broadcast/issues/717)) ([#718](https://github.com/jegr78/gt-racing-broadcast/issues/718)) ([b882454](https://github.com/jegr78/gt-racing-broadcast/commit/b882454c95435e70ef117f8efbdc22c396b056a1))
* **ui:** clean up the Control Center layout and refresh its screenshots ([#761](https://github.com/jegr78/gt-racing-broadcast/issues/761)) ([f46c88d](https://github.com/jegr78/gt-racing-broadcast/commit/f46c88deb4f2c09a1eb646cbe5870fd02ef5cdaa))
* **ui:** give Control Center link buttons AA text contrast ([#776](https://github.com/jegr78/gt-racing-broadcast/issues/776)) ([613c764](https://github.com/jegr78/gt-racing-broadcast/commit/613c764b70628eaeaf254b44127158aaf89b4611))
* **ui:** lift dimmed labels to WCAG AA contrast across the operator UIs ([#777](https://github.com/jegr78/gt-racing-broadcast/issues/777)) ([687157b](https://github.com/jegr78/gt-racing-broadcast/commit/687157b196f1a5e5d751b04c0daeeb208f2c2208))
* **ui:** show the capture and mic pickers for endurance profiles ([#724](https://github.com/jegr78/gt-racing-broadcast/issues/724)) ([172d29e](https://github.com/jegr78/gt-racing-broadcast/commit/172d29e0e28010a5e461fbd1c12da2e504942989))
* **ui:** show the solo device rows per template ([#735](https://github.com/jegr78/gt-racing-broadcast/issues/735)) ([#740](https://github.com/jegr78/gt-racing-broadcast/issues/740)) ([1419838](https://github.com/jegr78/gt-racing-broadcast/commit/141983833adcc0b203b83614dba6e4a3d0054a20))
* **ui:** stop the overlay builder erasing hidden telemetry slots on save ([#685](https://github.com/jegr78/gt-racing-broadcast/issues/685)) ([ec79202](https://github.com/jegr78/gt-racing-broadcast/commit/ec79202583f91acccf11ccae04660e617fa9e119))

## [1.11.0](https://github.com/jegr78/gt-racing-broadcast/compare/v1.10.0...v1.11.0) (2026-09-25)


### Features

* **obs:** add racecast obs benchmark for FULL vs ROBUST on the host ([#613](https://github.com/jegr78/gt-racing-broadcast/issues/613)) ([f5b758c](https://github.com/jegr78/gt-racing-broadcast/commit/f5b758caab0278cf431b36b9c968eb7854772cdc))
* **obs:** open the commentary mic while a local stint is on air ([#604](https://github.com/jegr78/gt-racing-broadcast/issues/604)) ([9a46bb8](https://github.com/jegr78/gt-racing-broadcast/commit/9a46bb82830048b94365e2306c18f7d5e1f92ec1))
* **obs:** report the backlog growth rate the host caused in the benchmark ([#637](https://github.com/jegr78/gt-racing-broadcast/issues/637)) ([3de7ae0](https://github.com/jegr78/gt-racing-broadcast/commit/3de7ae05f9b97f67880b97f8716df31ead386982))
* **obs:** resolve STINT A/B on the relay for the panel and Companion alike ([#605](https://github.com/jegr78/gt-racing-broadcast/issues/605)) ([15c0562](https://github.com/jegr78/gt-racing-broadcast/commit/15c0562d0eda0a02ed820fb0bb93c22ad8fa0930))
* **obs:** resolve the Splitscreen's visibility and audio on the relay ([#601](https://github.com/jegr78/gt-racing-broadcast/issues/601)) ([e1e7d48](https://github.com/jegr78/gt-racing-broadcast/commit/e1e7d4810cf1b3632e9c41118c36c2551556b5ff))
* **panel:** show the feed reset as the backlog fix, with its cost ([#612](https://github.com/jegr78/gt-racing-broadcast/issues/612)) ([00a2559](https://github.com/jegr78/gt-racing-broadcast/commit/00a25590f72b2172826ebeb53418ecb0092a36c1))
* **relay:** cut the local feed's latency to OBS ([#674](https://github.com/jegr78/gt-racing-broadcast/issues/674)) ([a016fed](https://github.com/jegr78/gt-racing-broadcast/commit/a016fedd633ad400e795941c007fc10ec4d6aa8d)), closes [#673](https://github.com/jegr78/gt-racing-broadcast/issues/673)
* **relay:** measure how far OBS is behind the fan-out live edge ([#610](https://github.com/jegr78/gt-racing-broadcast/issues/610)) ([6d3ff55](https://github.com/jegr78/gt-racing-broadcast/commit/6d3ff55d05026f3865e2abe92071d5fd12e8ddd1))
* **relay:** mix the commentary mic on macOS and Linux too, with a capture-clock check ([#676](https://github.com/jegr78/gt-racing-broadcast/issues/676)) ([1ae5f00](https://github.com/jegr78/gt-racing-broadcast/commit/1ae5f006e7885d819b5cf712ce34012b26151123)), closes [#675](https://github.com/jegr78/gt-racing-broadcast/issues/675)
* **relay:** publish each feed's inbound gap so the benchmark can record it ([#632](https://github.com/jegr78/gt-racing-broadcast/issues/632)) ([289dfb2](https://github.com/jegr78/gt-racing-broadcast/commit/289dfb2092d1c3df9f53ad99f6773b0bac60273c))
* **relay:** serve a local capture device as a feed ([#602](https://github.com/jegr78/gt-racing-broadcast/issues/602)) ([5c72e00](https://github.com/jegr78/gt-racing-broadcast/commit/5c72e00d12824ba43c8e727c34f97e284a097e87))
* **relay:** shed a stale backlog automatically, and report the A/V repairs OBS makes ([#635](https://github.com/jegr78/gt-racing-broadcast/issues/635)) ([ca92f19](https://github.com/jegr78/gt-racing-broadcast/commit/ca92f19a424e2b6a59c91fbd8325ed21eb67f7d6))


### Bug Fixes

* **ci:** un-break preview.yml and guard the YAML class that broke it ([#658](https://github.com/jegr78/gt-racing-broadcast/issues/658)) ([cfa4c11](https://github.com/jegr78/gt-racing-broadcast/commit/cfa4c113d59c22dc9a495e8307beaf2f919979ff)), closes [#638](https://github.com/jegr78/gt-racing-broadcast/issues/638)
* **cli:** open the browser without the frozen library path ([#579](https://github.com/jegr78/gt-racing-broadcast/issues/579)) ([f9aa243](https://github.com/jegr78/gt-racing-broadcast/commit/f9aa2434334e364290f66c5750eca80cd374ee80))
* **companion:** resolve the SPLIT button's audio from the on-air feed ([#599](https://github.com/jegr78/gt-racing-broadcast/issues/599)) ([171ae9c](https://github.com/jegr78/gt-racing-broadcast/commit/171ae9c760805e01aa42b2fb557b84563b87873f))
* **cookies:** keep only the platform's domains in the exported cookie jar ([#626](https://github.com/jegr78/gt-racing-broadcast/issues/626)) ([8720a92](https://github.com/jegr78/gt-racing-broadcast/commit/8720a9221494a256c69b98f7bf06b9d466542cd3))
* **obs:** catch a forward cursor jump and name a backlog the source caused ([#634](https://github.com/jegr78/gt-racing-broadcast/issues/634)) ([bf451a7](https://github.com/jegr78/gt-racing-broadcast/commit/bf451a70442ce0167eb03b0957d88588076cb056))
* **obs:** judge the benchmark by the media cursor and rejoin OBS after each restart ([#618](https://github.com/jegr78/gt-racing-broadcast/issues/618)) ([fe06176](https://github.com/jegr78/gt-racing-broadcast/commit/fe06176daaab5689a09176a5e81873d9dfcc6d1a))
* **obs:** narrow the benchmark's final-rejoin catch to errors and Ctrl-C ([#620](https://github.com/jegr78/gt-racing-broadcast/issues/620)) ([b0c2987](https://github.com/jegr78/gt-racing-broadcast/commit/b0c298762ecb42aa677f6c5df607f91309dc8f1c))
* **relay:** classify an ended YouTube broadcast by its live status ([#623](https://github.com/jegr78/gt-racing-broadcast/issues/623)) ([350f887](https://github.com/jegr78/gt-racing-broadcast/commit/350f887ffcafab1d2ff04c17a523675104e41019))
* **relay:** default a local feed's game audio to the capture card's own device ([#603](https://github.com/jegr78/gt-racing-broadcast/issues/603)) ([fe264e5](https://github.com/jegr78/gt-racing-broadcast/commit/fe264e50fb2b73fdda0fe080f8d401b46efa5b08))
* **relay:** derive streamlink's early stop from the fan-out stall watchdog ([#636](https://github.com/jegr78/gt-racing-broadcast/issues/636)) ([ba5d9ce](https://github.com/jegr78/gt-racing-broadcast/commit/ba5d9ced1e5405572ab6473799ff6fb744ca4552))
* **relay:** make NVENC local capture keyframes IDR so mid-stream consumers decode ([#667](https://github.com/jegr78/gt-racing-broadcast/issues/667)) ([d235907](https://github.com/jegr78/gt-racing-broadcast/commit/d235907e786e3052e637ab897d17d03e5415f06a))
* **relay:** measure the OBS rejoin's prefetch wait per serve instead of guessing it ([#630](https://github.com/jegr78/gt-racing-broadcast/issues/630)) ([ec73004](https://github.com/jegr78/gt-racing-broadcast/commit/ec73004689ecc7efb9ed719846b6e1204fc23a3f))
* **relay:** mix the commentary mic into the local capture so voice and picture stay in sync ([#672](https://github.com/jegr78/gt-racing-broadcast/issues/672)) ([2825e3d](https://github.com/jegr78/gt-racing-broadcast/commit/2825e3d25fd854f0273ffbc395a328c4d0a90c28))
* **relay:** name RESET, not ROBUST, as the backlog's next step, and add the behind-live runbook ([#627](https://github.com/jegr78/gt-racing-broadcast/issues/627)) ([76dcb3e](https://github.com/jegr78/gt-racing-broadcast/commit/76dcb3e280a7fb5d475dd8d2798017a18675d2ca))
* **relay:** re-find the commentary mic by name when its device id changes ([#669](https://github.com/jegr78/gt-racing-broadcast/issues/669)) ([52ca3aa](https://github.com/jegr78/gt-racing-broadcast/commit/52ca3aaa0075df36b194b1f3e40f22ed1e7ec5df))
* **relay:** rejoin OBS after a fan-out restart, once the HLS prefetch has landed ([#629](https://github.com/jegr78/gt-racing-broadcast/issues/629)) ([824c809](https://github.com/jegr78/gt-racing-broadcast/commit/824c8096ace670b41881881e0e5ff9aface3321c))
* **relay:** send the fMP4 init segment to every mid-stream feed consumer ([#607](https://github.com/jegr78/gt-racing-broadcast/issues/607)) ([3146724](https://github.com/jegr78/gt-racing-broadcast/commit/314672471a27bdaa361fc96e892d24ceb3df268d))
* **relay:** stop repeating OBS rebuilds that do not help ([#609](https://github.com/jegr78/gt-racing-broadcast/issues/609)) ([86ff302](https://github.com/jegr78/gt-racing-broadcast/commit/86ff3020c7633a3e5d4c903eca795a2a995e1c82))
* **relay:** warn when the YouTube cookie jar holds no login ([#625](https://github.com/jegr78/gt-racing-broadcast/issues/625)) ([d78abb0](https://github.com/jegr78/gt-racing-broadcast/commit/d78abb0f5cc9c1f05b9354c50dfaeef158d3d679))
* **report:** windowed render metric and a backlog-led finding ([#611](https://github.com/jegr78/gt-racing-broadcast/issues/611)) ([4694210](https://github.com/jegr78/gt-racing-broadcast/commit/4694210ca8a4a4154754eb7ef87c05ee8046c99c))
* restore the CLI and Control Center cleanup [#646](https://github.com/jegr78/gt-racing-broadcast/issues/646) reverted ([#654](https://github.com/jegr78/gt-racing-broadcast/issues/654)) ([ceff820](https://github.com/jegr78/gt-racing-broadcast/commit/ceff820a6b4b570699603222ef7272b825e3c162))
* **setup:** share the capture card source for the tyres/fuel crop ([#600](https://github.com/jegr78/gt-racing-broadcast/issues/600)) ([4a98921](https://github.com/jegr78/gt-racing-broadcast/commit/4a98921a2e6fc68c6f530c52c958a26839c8c0f8))
* **update:** stage update, profile import and restore under the install ACL ([#663](https://github.com/jegr78/gt-racing-broadcast/issues/663)) ([cfa520e](https://github.com/jegr78/gt-racing-broadcast/commit/cfa520ed08c8b80ef19490f63d7fe60bdf042f76))

## [1.10.0](https://github.com/jegr78/gt-racing-broadcast/compare/v1.9.0...v1.10.0) (2026-08-28)


### Features

* **smoketest:** verify the event core after a toolchain update ([#571](https://github.com/jegr78/gt-racing-broadcast/issues/571)) ([d6a3874](https://github.com/jegr78/gt-racing-broadcast/commit/d6a38747b7b33c58d6712fcbb00536a83cb35dd9))
* **tools:** render league broadcast assets from a profile asset kit ([#562](https://github.com/jegr78/gt-racing-broadcast/issues/562)) ([774e2f3](https://github.com/jegr78/gt-racing-broadcast/commit/774e2f3b1983355f8de046594171dfb50ed8c097))


### Bug Fixes

* **event:** launch OBS and Discord without the frozen library path ([#573](https://github.com/jegr78/gt-racing-broadcast/issues/573)) ([45766d6](https://github.com/jegr78/gt-racing-broadcast/commit/45766d65ea416b49555a21fc95db126ff97fb2ac))
* **hooks:** only treat a real merge as a merge ([#566](https://github.com/jegr78/gt-racing-broadcast/issues/566)) ([05dc572](https://github.com/jegr78/gt-racing-broadcast/commit/05dc5729e9ee199dc8511aa7d4e3568e68f8e03f))
* **relay:** make the program-audio join decodable on an fMP4 feed ([#578](https://github.com/jegr78/gt-racing-broadcast/issues/578)) ([7450224](https://github.com/jegr78/gt-racing-broadcast/commit/7450224e4d194854b7373bbe339a514ed0e944db)), closes [#576](https://github.com/jegr78/gt-racing-broadcast/issues/576)
* **smoketest:** confirm the sheet transition per row, not the webhook's HTTP result ([#574](https://github.com/jegr78/gt-racing-broadcast/issues/574)) ([490ec2d](https://github.com/jegr78/gt-racing-broadcast/commit/490ec2d71a9010f0ad7cd7d2af72eb08dee71553))
* **ui:** keep serving after the OS reaps the frozen build's temp dir ([#564](https://github.com/jegr78/gt-racing-broadcast/issues/564)) ([9a30f54](https://github.com/jegr78/gt-racing-broadcast/commit/9a30f54450bba51e75390d1b272f75628d6f2708))

## [1.9.0](https://github.com/jegr78/gt-racing-broadcast/compare/v1.8.0...v1.9.0) (2026-08-03)


### Features

* Arch Linux (pacman) support for install-tools and install-apps ([5080d2a](https://github.com/jegr78/gt-racing-broadcast/commit/5080d2aa6c46ecf9e17ac9d7c13ef208451ac802))
* **hud:** brand tile colours, qualifying best lap, relay mode ([#555](https://github.com/jegr78/gt-racing-broadcast/issues/555)) ([#557](https://github.com/jegr78/gt-racing-broadcast/issues/557)) ([c6c9446](https://github.com/jegr78/gt-racing-broadcast/commit/c6c9446bdaed6570afbbbc927917106070f35d2b))
* **install-apps:** install the apps with pacman, and stop re-installing plugins ([f0a5399](https://github.com/jegr78/gt-racing-broadcast/commit/f0a53993a5da1e622ff279565b5d303d6839c980))
* **install-tools:** install the tool chain with pacman on Arch ([2cca61d](https://github.com/jegr78/gt-racing-broadcast/commit/2cca61d75f6055e86d6c209cf74f7c944b9b6df8))
* solo mode, GT7 telemetry + GT Racing rebrand (merge epic [#300](https://github.com/jegr78/gt-racing-broadcast/issues/300)) ([d0c8713](https://github.com/jegr78/gt-racing-broadcast/commit/d0c8713f28ea45512102d1621e6334d5e305cff5))


### Bug Fixes

* **codeql:** close probe socket + drop redundant test import ([#552](https://github.com/jegr78/gt-racing-broadcast/issues/552)) ([e098b52](https://github.com/jegr78/gt-racing-broadcast/commit/e098b5203324e9ce464ae9d76a7b85910c4a993f))
* **event:** hand the login session's runtime dir to GUI apps started over SSH ([#560](https://github.com/jegr78/gt-racing-broadcast/issues/560)) ([9809312](https://github.com/jegr78/gt-racing-broadcast/commit/9809312743d034fe004165f7c22392b1cfda1b91))
* **media:** force-overwrite clip downloads so a stale/placeholder file refreshes ([#553](https://github.com/jegr78/gt-racing-broadcast/issues/553)) ([ad243df](https://github.com/jegr78/gt-racing-broadcast/commit/ad243df4f0a0306a7ea53fb04e23d7ed67495e72))
* **obs-browser:** send Arch hosts to the package, not a CEF source build ([c402e89](https://github.com/jegr78/gt-racing-broadcast/commit/c402e89cd20cc6de1aaf80546b8fdee8be169f3d))
* **obs:** hide Discord outside the Interview scene in the endurance collection ([#559](https://github.com/jegr78/gt-racing-broadcast/issues/559)) ([588550d](https://github.com/jegr78/gt-racing-broadcast/commit/588550d8881903368818ddf8430eb2179661dc2f))

## [1.8.0](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v1.7.1...v1.8.0) (2026-07-19)


### Features

* **companion:** reorganise button board — 3 topic pages, colour-coded, fixed labels ([#549](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/549)) ([70594a0](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/70594a086d380a04a36c97a39f7775c5e1e58a0a))
* inbound feed-stall signal — quiet-yellow health for source jitter ([#535](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/535)) ([#543](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/543)) ([b328ec0](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/b328ec03331bafb0ef538e95f3f1c4a63f09fea2))
* persistent obs-websocket connections — kill the connect-per-poll churn ([#537](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/537)) ([#544](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/544)) ([4a0824a](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/4a0824a92edd4f7379e344139508a98db55afce3))
* **relay:** trailing-cursor prebuffer to eliminate source-jitter stutters ([#533](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/533)) ([#539](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/539)) ([4838245](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/483824512ef73677d0bdbe430a566c31d16835be))
* **report:** show host CPU/RAM/network in the post-event report ([#536](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/536)) ([#542](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/542)) ([bb89b7b](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/bb89b7bf5f3bf3622b66d7b1789c3c8e49ee378d))
* Trailer broadcast video (Assets-managed, OBS scene, Panel + Web Buttons) ([#547](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/547)) ([c75875f](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/c75875f54fdbac64e49662817aebd0df4aa99b63))


### Bug Fixes

* **console:** accept Companion v5 backtick version marker for Web Buttons ([#546](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/546)) ([c3d30c5](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/c3d30c508a8148a3fef7c42b3608960ad963a2b4))
* **discord:** surface the real Discord auth error (invalid_scope) instead of a misleading 400 ([#531](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/531)) ([c70261e](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/c70261e7de18f7373c1406e182399fc3aaf9e61c))
* **obs-ws:** clear CodeQL alerts from the persistent-connection change ([#537](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/537)) ([#545](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/545)) ([862cbd2](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/862cbd2f7628efd391d1e637ef3a0a3c55045d2a))
* **panel:** resolve SPLIT audio from the on-air feed (server-side) ([#534](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/534)) ([#541](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/541)) ([72aab1b](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/72aab1be0434c0729c31bc330c1d1bed485304b1))
* **relay:** use math.isfinite for the prebuffer NaN/inf guard (clears CodeQL) ([#533](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/533)) ([#540](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/540)) ([2b796cf](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/2b796cf51d2a96360514e58c8e0a390da2a4e33d))

## [1.7.1](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v1.7.0...v1.7.1) (2026-07-17)


### Bug Fixes

* **event:** make event stop idempotent — a second stop is a no-op ([#524](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/524)) ([#526](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/526)) ([c7f8c6b](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/c7f8c6b2e7c5e3b50be9c0e70ee42de11620ba84))
* **panel:** program preview self-reschedules — no permanent wedge ([#520](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/520)) ([#521](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/521)) ([2d9d0aa](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/2d9d0aa038b43683069691fa8649e54a7743caa2))
* **report:** gate the log bundle by session freshness ([#519](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/519)) ([#527](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/527)) ([504ac6e](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/504ac6e8cae3fc1f2b137ebe3e1ec5d8745f7925))
* **report:** timeline shows the part label + keeps teardown events ([#523](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/523)) ([#525](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/525)) ([09af9c7](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/09af9c7e6641e9abdb3f8a238b148d1a364331d4))

## [1.7.0](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v1.6.0...v1.7.0) (2026-07-17)


### Features

* 12 new full-page Stint graphics (info + starting grid) ([#516](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/516)) ([f8d9618](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/f8d9618a4b8a306f820ccc6162df1e99df6fa62c))
* **panel:** single-content Director Panel — drop PROGRAM/SETUP tabs ([#518](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/518)) ([e3dbf5d](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/e3dbf5d0c1ae4c21ddb77e14ced66864b7f00ed9))

## [1.6.0](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v1.5.5...v1.6.0) (2026-07-16)


### Features

* **panel:** Feeds block — ARM/STOP per feed + real served resolution ([#514](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/514)) ([18de150](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/18de150da49856092556d262782dfc111025c1a1))
* **relay:** /next auto-stops the freed feed + manual-arm default ON ([#489](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/489), [#492](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/492)) ([#508](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/508)) ([309e1ec](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/309e1ecf4e5589b0b34e3c8b557b8fce93420ec3))
* **relay:** classify source-not-live states + distinct reason + churn dampening ([#495](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/495) core) ([#502](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/502)) ([106b64a](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/106b64a6ed13e4158718695cf0fcb8e5e452dc7d))
* **relay:** cursor-progress OBS freeze detector — instrument + auto-RESET ([#488](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/488)) ([#513](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/513)) ([6c46690](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/6c466904e3f96505a08c4ef7207fd85ebb7cee99))
* **relay:** on-air auto-cover — raise the Standby Cover on an offline on-air source ([#495](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/495)) ([#507](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/507)) ([a1340e0](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/a1340e07d3c147d62ca1eabbd52c9c1be11844c0))
* **relay:** opt-in two-stage feed scheduling — manual arm/disarm ([#492](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/492)) ([#499](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/499)) ([d56775d](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/d56775d1a7d031faf22c163f45d7a7875b842533))
* **relay:** robust ingest — quality profiles + auto-step-down ([#493](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/493)) ([#506](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/506)) ([99453df](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/99453dff4d01adffc70d95dab2abb5394d3d4889))


### Bug Fixes

* **relay:** auto-resync a drifting OBS feed via GetStats render-skip rate + graduated stall ([#488](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/488)) ([#504](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/504)) ([626e382](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/626e382932d3dd4e6a9d493bb0afb4927941e252))
* **relay:** detect + recover ping-pong/cockpit desync (Resync action + consistency guard) ([#494](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/494)) ([#498](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/498)) ([ac1861f](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ac1861ff45d23b90d2ebc43356e202699e5e8db9))
* **relay:** enforce single-pull invariant on all feed-activation paths ([#491](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/491)) ([#496](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/496)) ([89a37d9](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/89a37d9a90995f3dc583a9bc06a45c169db902c6))
* **relay:** retry the sheet-webhook push with bounded backoff ([#490](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/490)) ([#501](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/501)) ([0f73089](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/0f73089846aea5d5eb64123e7cbce81098d78982))
* **report:** attribute same-URL back-to-back stints distinctly + flag desync windows ([#500](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/500)) ([#503](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/503)) ([e09fe8b](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/e09fe8b2bcc2da72c80053bd8e43bc01e037a427))
* **ui:** profile-switch restart banner offers relay only, not Companion ([#512](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/512)) ([3744846](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/3744846ef25221fe953eb9b84c6abc6cd1cecb42))

## [1.5.5](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v1.5.4...v1.5.5) (2026-07-11)


### Bug Fixes

* **producer:** pin gviz headers=1 so the Producer tab parses (Home card + Parts stream keys) ([#486](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/486)) ([bc77c2d](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/bc77c2d838f3f0259a731646cb0a3dd19f05f0b1))

## [1.5.4](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v1.5.3...v1.5.4) (2026-07-11)


### Bug Fixes

* **media:** pass the real cookie jar to get-media so frozen Intro/Outro stop 403ing ([#482](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/482)) ([7444e60](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/7444e606af2280e979a421a8ce02911f6f8336a4)), closes [#481](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/481)
* **obs:** dedupe Stint scene-item ids so HUD and Race Weather 1 stop cross-firing ([#479](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/479)) ([7951047](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/7951047760af965e98ab28da8e7d114ffd07135a)), closes [#478](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/478)
* **report:** compute health/on-air bands per on-air window so uptime can't exceed 100% ([#483](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/483)) ([c5fe0ef](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/c5fe0ef486cb2f11105dad80aa97d42de49d0796))


### Performance Improvements

* **relay:** cache the program-monitor screenshot to stop the obs-websocket connection storm ([#484](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/484)) ([ba0310e](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ba0310e8508f262062c40773b175123b617c7a4d))

## [1.5.3](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v1.5.2...v1.5.3) (2026-07-11)


### Bug Fixes

* **console:** allow race/qualifying mode switch over the Funnel as a director op ([#470](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/470)) ([30ba47b](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/30ba47bb58f570de0f2966ede3a3e8511ce46877))
* **relay:** make a qualifying-mode downgrade loud instead of silent ([#473](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/473)) ([5aa98f7](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/5aa98f7244e6b14a928c492bd27f3715c8b49c95))
* **relay:** record + report feed drop-recoveries, and [@here](https://github.com/here) on churn ([c382e45](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/c382e4536e5282a888f1328d074973cc97d50947))
* **relay:** recover the on-air feed cleanly after a fan-out stream restart ([#475](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/475)) ([c9245e2](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/c9245e2efac22b2eda294fc532110c75d8aa33e1))
* **relay:** reliably bring up the relay after clearing a stale port holder ([#468](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/468)) ([f005321](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/f005321f978a8928ce6ef812e56cad8c3becc7ea))

## [1.5.2](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v1.5.1...v1.5.2) (2026-07-10)


### Bug Fixes

* **cloud:** harden cloud GPU box for unattended stop/start + preflight Companion probe ([#464](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/464)) ([3ae67ae](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/3ae67aee5c1efd0ade1a4530a20f7fe16a7ea612))

## [1.5.1](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v1.5.0...v1.5.1) (2026-07-08)


### Bug Fixes

* **overlay:** let team logos align left/right in the builder (no more forced center) ([#451](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/451)) ([a865ee0](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/a865ee05026d6115c9f8ce4eca38f0312615a886))
* **relay:** harden TEAM_NUMBER_RE against polynomial ReDoS (CodeQL [#170](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/170)) ([#453](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/453)) ([83ddb50](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/83ddb5069435d943ed339ebb119cbcae17e1648e))

## [1.5.0](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v1.4.0...v1.5.0) (2026-07-06)


### Features

* capture ad-hoc on-air stream substitutions (Discord + Director Panel + report) ([#418](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/418)) ([99f5b30](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/99f5b300b846ca3adb1cff62c97735df00ec5ebd))
* **cloud:** auto-reboot at end of provision (default on, PROVISION_REBOOT=0 opts out) ([#434](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/434)) ([f0e8a9d](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/f0e8a9de882920eebb82f8ebbaea105e786f54be))
* **cloud:** one-shot GPU-box provisioning script ([#395](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/395)) ([52c6943](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/52c69439736713b349bcdc13485b6708e13d04db))
* **cloud:** prepare-event.sh — per-event prep for the cloud producer box ([#443](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/443)) ([6c9b95c](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/6c9b95c84c9ced45575ba042c96a387eda5f7d85))
* **discord:** join a league voice channel via RPC (CLI + Control Center + auto-join) ([#427](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/427)) ([534783f](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/534783f15217063f7f1ad2278393f45cff9cbafb))
* **event:** last-part end auto-stops the event with report + Discord; report fixes ([#439](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/439)) ([772ad4a](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/772ad4a4271857967fdcf6a6015f7b0834647e0a))
* **event:** leave the Discord voice channel on event stop (mirrors auto-join) ([#440](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/440)) ([41c6a6a](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/41c6a6ae4520599ae19ce19513c7953475e62c10))
* **event:** qualifying in the event start/stop lifecycle ([#441](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/441)) ([d8753cc](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/d8753ccef23985ac356d7dc7578380ef4e40a066))
* hide OBS-only assets from the crew Graphics browser + add it to Director Panel & Race Control ([#415](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/415)) ([fa7919f](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/fa7919f1225288c95abc8a8ff968b570b4c73c76))
* **install:** current yt-dlp binary + min-OS gate on Linux ([#412](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/412)) ([cc5a5e5](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/cc5a5e51e17e94a335639fa5486ac209ec381239))
* **obs:** auto-switch OBS scene collection on event start ([#429](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/429)) ([a69037d](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/a69037d26b0af78c1d3dececae6a819906f78bac))
* **obs:** forced OBS refresh at event start + Director-Panel refresh action ([#436](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/436)) ([3a8caf6](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/3a8caf67b689577ca5ca30bdb175493f5c04c276))
* **obs:** log OBS stream start/stop to the relay log (upstream kbps + uptime) ([#438](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/438)) ([0fd25a4](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/0fd25a4e2988957cae391d842ee34cdc77be6002))
* **obs:** park OBS on Standby at event start (default-on, never cuts a live program) ([#437](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/437)) ([3603486](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/3603486193a64ceae63781539098e85aca082cee))
* **panel:** Director-Panel broadcast Part control (start/stop Parts, headless SSH bring-up) ([#395](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/395)) ([#423](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/423)) ([5eadd25](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/5eadd259d6abf103d0973e5f30391d3ca6c0697a))
* **panel:** two-tab Director Panel layout (PROGRAM/SETUP) ([#419](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/419)) ([a26a732](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/a26a7329b45a358d32c11b44968fbbcb4beccb02))
* **relay:** back-to-back stint continuity (same-URL feed, no dup pull / no cut) ([#417](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/417)) ([eca0727](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/eca07274ff545dc244a96b3aedade965d3091e44))
* **relay:** hide pure-placeholder graphics from the browser list ([#416](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/416)) ([2c0da7c](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/2c0da7cec54b2ca145f786090964ec5b9fef65c8))


### Bug Fixes

* **cloud:** auto-configure RustDesk in provision (password + ID on first boot) ([#432](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/432)) ([bcc6dd1](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/bcc6dd138ce9aaffd356836633ff599e7fe0e976))
* **cloud:** dedicated racecast user + provision robustness (install-to-home, ~/.config, set -e) ([#430](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/430)) ([337a6a7](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/337a6a7b6a8eeb462a76d5b6f4a7d6fafc37e290))
* **cloud:** harden group name (id -gn) + uniform SIGPIPE-safe snap probe ([#395](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/395)) ([ddd00eb](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ddd00eb703054d6c57e3c1c55c4584b6e624b228))
* **cloud:** install racecast as the login user (user-owned tree) + SIGPIPE-safe GPU probe ([#395](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/395)) ([71af210](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/71af21030212242a1295ba61043275b7a2cb83c0))
* **cloud:** ldconfig after the driver install so the NVENC verification is honest ([#433](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/433)) ([d812894](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/d812894938f0456eea23686a49683e9dac989bcf))
* **cloud:** make the Linux/cloud producer bulletproof — streamlink floor, driver, headless X, PipeWire audio ([#395](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/395)) ([#422](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/422)) ([ab53eb3](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ab53eb3845edb97fbd56e0acca1a89912700acee))
* **cloud:** provision completeness — required Tailscale join + full verification gate ([#431](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/431)) ([14f3446](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/14f3446c8ccd8eecf49baedcf112d4688e3f517d))
* **discord:** close out voice-join follow-ups — bounded reads, non-interactive auto-join, read-only status (F1–F3 + cosmetics) ([#428](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/428)) ([7bcf6b6](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/7bcf6b64f8c4f5f1e1fa17d8c7b2fb4e97d0970c))
* **install:** install libatomic1 before the companion-pi step on Linux ([#414](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/414)) ([ead6f50](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ead6f50762cda9771219306bc74de9d6122d5e9a)), closes [#413](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/413)
* **install:** run apt-get update before apt-get install ([#410](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/410)) ([6b35ecf](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/6b35ecfdbf5b91db8fd09307d17fe36885030cbe)), closes [#408](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/408)
* **obs:** YouTube stream target needs a concrete ingest URL, not "auto" ([#399](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/399)) ([#435](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/435)) ([7656eb0](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/7656eb0e1435ff66689a5d2254fd40bb28d345ab))
* **panel:** fold Part-control review follow-ups (share obs-ws poll, freeze modal Part) ([#395](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/395)) ([#424](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/424)) ([613481b](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/613481b325ceaf7b961572b488ddfd8c151b4791))
* **panel:** unify race/qualifying into one mode-aware schedule block ([#444](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/444)) ([fd5e3f4](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/fd5e3f424393b0e8be5dddf28fadc7ac0cf3ba89))
* **preflight:** re-tune CPU/RAM thresholds + GPU-aware core floor ([#395](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/395)) ([#425](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/425)) ([e850f36](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/e850f36c7184c01fe830c53f6b52c96ccd51f8cd))
* **report:** scope the post-event report to the current event, bundle logs + hostname ([#442](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/442)) ([85e1098](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/85e10987a950cf555b88eb5e853f7296c1e16c88))
* **ui:** style the report Download link as a button ([#420](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/420)) ([ce9de6b](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ce9de6b21c7e691a2bd7cb3fab1c1d4fbc38c319))

## [1.4.0](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v1.3.0...v1.4.0) (2026-07-02)


### Features

* **brands:** per-league brand-logo override via Sheet + profile export ([#370](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/370)) ([e1b5d78](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/e1b5d786106a4b07a4b87b544690fc0e5fe8dac0))
* **cockpit:** commentator → director cue-back ([#377](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/377)) ([#380](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/380)) ([6136b58](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/6136b583021be1b7ff1451a787c0fbbe75516bc0))
* **console:** event notes — Sheet tab + toggleable modal in director panel, cockpit & race control ([#383](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/383)) ([6179e83](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/6179e8338f66975670974135e3a1e4fbe9beac48))
* **console:** producer role implies director + race_control ([#374](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/374)) ([0acf1bf](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/0acf1bfbd04ce8e7bca0067eec2f293cade3f051))
* **console:** version badge + Help button on Director Panel, Cockpit & Race Control ([#375](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/375)) ([3778bdd](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/3778bdd541879a1e3875d3044666d30a44a1a7df))
* flag-status graphics (parallel to the flag-text chip) ([#372](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/372)) ([cdb9b85](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/cdb9b85c935c0d85f1989a24e06d5ab879eba27e))
* Intermission scene — graphic + looping music + broadcast-chat box ([#368](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/368)) ([f4e3f28](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/f4e3f28ef38e2d43889ac5b91312456ebfc45e93))
* **obs:** director per-take transitions — Cut/Fade/Stinger on the Director Panel ([#390](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/390)) ([b06ed8e](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/b06ed8e3140d42d62e7877c0a9419f6cda5572f9))
* **obs:** Sheet-driven OBS stream target (service + key per Producer Part) ([#399](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/399)) ([44d7606](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/44d7606723f3e8eb296061a34c1e95737f078bbd))
* on-air program-audio monitor (Director Panel / Cockpit / Race Control) ([#405](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/405)) ([cdbbf43](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/cdbbf430aa6dacc023135c24c1be3780354e61f4))
* **panel:** batch-apply Top-3 teams in one action (no live duplication) ([#373](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/373)) ([fcb648a](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/fcb648a8c1043742b8016ed8c0d091d423d92372))
* **panel:** move Cues to the top, between PGM and Live Preview ([#392](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/392)) ([a2649f5](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/a2649f581288e7beef725b7dbf20be12303bdc80)), closes [#385](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/385)
* **race-control:** Race Control → commentator info channel ([#376](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/376)) ([#379](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/379)) ([5167c71](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/5167c71c34dff88312f91525e60d678bdeb74295))
* **relay:** auto-failover to the Intermission scene on confirmed on-air feed loss ([#382](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/382)) ([11c6335](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/11c63350622a46b2a3239b1dc337ce85986a12f4)), closes [#378](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/378)
* **relay:** default RACECAST_FEED_FANOUT to on (live-verified), keep the switch ([#365](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/365)) ([21ea8f3](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/21ea8f328de805efa2e498e4af9c14db08a56ea6))
* **relay:** relay-side feed fan-out — fix stale-on-activation glitch + free preview ([#358](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/358)) ([#360](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/360)) ([49df8f7](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/49df8f78a2d5db7bfd3cef02597ce4ee3a3bdf4a))
* **report:** post-event report — CLI + Control Center view + Discord send ([#388](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/388)) ([f593219](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/f593219288d250f737c9c0b795518e0cfd07ab12))
* **ui:** live resource monitor — Control Center System card + health-history charts ([#389](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/389)) ([f2755d3](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/f2755d33252aad141171ea399e7fe0faa487f0d4))


### Bug Fixes

* **assets:** handle Google Drive's modern &lt;form&gt; download interstitial ([#393](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/393)) ([308b1f9](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/308b1f9db936568cc18878a22e82e5e8df263b33)), closes [#386](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/386)
* **assets:** reset graphics/media to placeholder when the Sheet drops a link ([#394](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/394)) ([b500567](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/b5005670dd7b15b9ade15cb5c6aa2d9b90e48d37)), closes [#387](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/387)
* **broadcast-chat:** recover a frozen YouTube reader + Refresh button ([#294](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/294)) ([#362](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/362)) ([5d1f1c3](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/5d1f1c33311e0871dcec767a13da6fe105b6181f))
* **broadcast-chat:** Refresh button shows a "Refreshing…" state ([#363](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/363)) ([0200a00](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/0200a0046d0881cc8a7e5d1af15eda822cb1ce43))
* **console:** style the Event Notes modal Close button ([#391](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/391)) ([e74e375](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/e74e3758d33fc34e2661a437c277c62d6af45d52)), closes [#384](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/384)
* **director:** style transition Duration input + add UI visual-verification gate ([#397](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/397)) ([#401](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/401)) ([c228c29](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/c228c298207f94571741e92180b9304c668dd533))
* **intermission:** rename background source off scene-name collision; skip music in get-graphics ([#371](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/371)) ([c72d191](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/c72d191212eb94bb07c5c4e5a5e75af72f47ca7c))
* **obs:** per-scene HUD groups so splitscreen CURRENT/NEXT labels survive import ([#366](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/366)) ([1957463](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/19574639cfaa8456ef942b52ef0ff295e034b444))
* **overlay-builder:** allow deselecting a slot (back to nothing-selected) ([#396](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/396)) ([2dc1942](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/2dc194272574dd922a08154c1dd70d6077001c09))
* **relay:** silence self-healed fan-out reconnect health pings + log streamlink stderr ([#367](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/367)) ([0165cc0](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/0165cc02096c02cc595e68d5b188c5662a646fc7))
* **resources:** resolve CodeQL py/mixed-tuple-returns + post-merge security-check hook ([#400](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/400)) ([82426c5](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/82426c546af02a24ac341d7b47ed529e76d630ef))
* **tooling:** self-gate the post-merge reminder hook on the Bash command ([#402](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/402)) ([418ca7f](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/418ca7f424ef20408f8c53b699e69d453dddb8aa))
* **ui:** show a preview tile for audio media (Intermission Music) ([#403](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/403)) ([a29c0ce](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/a29c0ce123d5c8a7fbbbe8cb81604e12d51ece50)), closes [#398](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/398)
* **ui:** stop overlay-builder Fit-mode scrollbar jitter on Windows ([#369](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/369)) ([44a276a](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/44a276a3e22e4901479a37a2d167b99911087974))

## [1.3.0](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v1.2.0...v1.3.0) (2026-06-28)


### Features

* **assets:** neutral placeholders for missing OBS graphics/clips ([#357](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/357)) ([ecffd3c](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ecffd3c0fe7f9eb7e057f0c36cb7bd119477310a))
* **broadcast-chat:** compose-popup button (native YouTube/Twitch chat) ([#355](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/355)) ([b19b195](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/b19b195d23c56e4fe1b1befdd980bab181183a9c))
* **broadcast-chat:** render custom/image emotes (YouTube + Twitch first-party) ([#353](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/353)) ([b83df0c](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/b83df0c2e4e953ed651a19330e106bb9a8256c3e))
* **broadcast-chat:** render standard YouTube emoji as Unicode glyphs ([#345](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/345)) ([fab2739](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/fab273979c34116e390dcb571948fff88d51958a))
* **cockpit:** read-only stint plan below the race timer ([#354](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/354)) ([86946b2](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/86946b2bc666b3360f9a8be6582a8822326df959))
* **preview:** usable Director Panel live preview — per-second stills + off-air audio meter ([#359](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/359)) ([1b7fc58](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/1b7fc58848961f84fd8304201a04c8a88f5688ba))


### Bug Fixes

* **broadcast-chat:** make the /panel compose button clickable on desktop ([#356](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/356)) ([e2ddff4](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/e2ddff4e03a020a5909cc3b0533fdc9819d1fd1f))
* **media:** retry get-media downloads on transient YouTube HTTP 403 ([#348](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/348)) ([ce45c93](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ce45c93f89e966ceaae7ea18c579df0990882e5a)), closes [#344](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/344)
* **relay:** give streamlink yt-dlp's UA + cookies on the YouTube serve ([#350](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/350)) ([385bde2](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/385bde29b42f2ab6aeb9a95d7a36a355f658973d))

## [1.2.0](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v1.1.0...v1.2.0) (2026-06-26)


### Features

* **builder:** align toolbar, undo/redo, and snap grid for the overlay builder ([#333](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/333)) ([afc7873](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/afc78739f8b0d192aa8ccf27ae604f930db600bb))
* **builder:** Bold / Italic font controls in the overlay builder ([#330](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/330)) ([756cf3b](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/756cf3b6645356b120373f056a86763ff9389f38))
* **console:** Funnel auto-enable defaults on (opt-out) ([#332](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/332)) ([ba1f469](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ba1f469d5c814533fc4e73d9b04a3a4d35e9abff))
* **hud:** color-coded race-condition flag (Sheet / Panel / Companion) ([#331](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/331)) ([aeed4b8](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/aeed4b8e2e8808482fe77512cdad490d2b1909d6))
* **hud:** per-team Brand Name element + builder hide/show toggle ([#328](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/328)) ([6824f92](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/6824f92227c49d8bbb51acf3722e9bf934add796))
* **overlay:** align caution flag colors + checkered pattern + Code 60 emblem ([#339](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/339)) ([a2e6d7f](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/a2e6d7f49e21a54732ae6c73f3bda8ee838b2b18))
* **overlay:** canvas zoom + slanted (parallelogram) builder edges ([#338](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/338)) ([842ed2a](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/842ed2a4a4810a55190f18ff9e39a4d7ff200718))
* **overlay:** editable Clock field in the builder Preview-data panel ([#343](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/343)) ([acb035e](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/acb035e6df75e7798a9c7b1a2d4eb88f9b54b076))
* **overlay:** editable Preview-data panel in the visual builder ([#340](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/340)) ([df9dd0e](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/df9dd0e541a18d5a5f29064c9683fb32822f1524))
* **overlay:** sync the per-league POV box to the OBS Feed POV source ([#337](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/337)) ([c25a32a](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/c25a32aec90b66286d3b031bdd056ac3336986ba))


### Bug Fixes

* **overlay:** self-host true font weights & styles (real bold/italic) ([#342](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/342)) ([9c3be3c](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/9c3be3c159c01b13b71b2b472fc3c20a1c740a4c))
* **panel:** keep car number in team dropdowns; strip only in HUD ([#341](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/341)) ([70c0b05](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/70c0b05a120c6224558fcadc81e8e497c45dfb47))
* **sheet:** make the race-condition Flag setup-write deployable ([#336](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/336)) ([d8b9d15](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/d8b9d151b58c7ca49c2326be4def182d239a113a))

## [1.1.0](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v1.0.1...v1.1.0) (2026-06-25)


### Features

* **cockpit:** compact two-column cockpit layout ([#310](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/310)) ([55b1e73](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/55b1e732ea93968785ed896f9a9c83f06ec7207f))
* **console:** On-air stint/streamer banner on the Race Control desk ([#299](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/299)) ([4ea70ae](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/4ea70aefc0db0b3b9ba24ebf7d3a3f48cb91e2cb))
* **console:** read-only YouTube broadcast-chat in /console pages ([#296](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/296)) ([57c4e73](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/57c4e73d18f68cc0c2b63af77a3eca8fee55b470))
* **console:** Twitch support for the broadcast-chat reader ([#297](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/297)) ([ba3478f](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ba3478f089358060bd0c2d865ae0fcadc1365266))
* **events:** producer takeover + OBS stream start/stop notifications ([#317](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/317)) ([#323](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/323)) ([e6aeebe](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/e6aeebe6cb0fcfeff201fe23cd76e20e77a53111))
* Health Monitor dashboard (relay-served, SQLite time-series, /console) ([#282](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/282)) ([4cf6ac6](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/4cf6ac6e8dfeb025f25f46aa5fab1222c88ae6ed))
* **health:** Health Monitor extensions — OBS stats, connectivity, feed quality ([#283](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/283)) ([0ce12ad](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/0ce12ad4ee41fe64bca384b2beb4844f861a8609))
* **obs:** bake 300 ms Fade show/hide into POV feed + Stint graphics ([#293](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/293)) ([8858c10](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/8858c10e8d417d867eb412562ca6227a03e52b58)), closes [#291](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/291)
* **panel:** Start/Stop the OBS stream from the Director Panel ([#295](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/295)) ([#298](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/298)) ([33170f8](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/33170f859eed241a7248aea891873919ffccf54e))
* **preview:** embed probable next release version in preview identity ([#286](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/286)) ([a3b54a1](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/a3b54a15dfac4ae91fb0ef84a5cadbfea2dab779))
* **relay:** self-healing relay start (converge to one current relay on 8088) ([#289](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/289)) ([e3456c9](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/e3456c927c7693ea3475f28b84e025492398d13a))
* **ui:** Funnel takeover toggle on the Control Center Home ([#288](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/288)) ([e57ff5f](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/e57ff5fdde033721b0e226697d1af7f17ca9536b))
* **ui:** Kill stale relay button (Control Center) ([#284](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/284)) ([2e3a697](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/2e3a6973ab531e1bde8ded8ac28506a0c706066f))
* **ui:** persist Control Center action output to runtime/logs/app.log ([#316](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/316)) ([94a300a](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/94a300a129223c3d80445971091f0cd0e215c79c))
* **ui:** Producer schedule + one-click takeover on the Control Center Home ([#292](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/292)) ([2706e4a](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/2706e4a0f02682117318fb015d4cf3c0342cdfa4))


### Bug Fixes

* **build:** tolerate a transient localhost timeout in the racecast-ui smoke test ([#315](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/315)) ([41e9e98](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/41e9e98b251fddca1ce632c079ab34b4e0e71964))
* **console:** add Health Monitor card to the /console launcher ([#290](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/290)) ([839e4f2](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/839e4f2e605031a24fd1a48652544dcc52971f0d))
* **console:** fixed-height scrolling chat boxes + cockpit side-by-side layout ([#309](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/309)) ([d2fa742](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/d2fa742c076646f971a8faf91406dab0160c248c))
* **console:** strip the auth token from the URL on all token-bearing pages ([#325](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/325)) ([e75e543](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/e75e543a98176f8b6a9170def0e38a277f5cc6dc))
* **logs:** throttle + URL-shorten the streamlink pump (stops 662 MB feed-log flood) ([#318](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/318)) ([8738a3c](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/8738a3cc114c55c79cad2c26dfae18e1ef1a095f))
* **obs:** clean obs-websocket closing handshake (1000, not 1006) ([#321](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/321)) ([8aaf1ee](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/8aaf1ee575cfd14f40c0a99d6911772147df0509))
* **panel:** pin director chat rail to fixed-height, no-shrink boxes ([#311](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/311)) ([4661752](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/4661752db0f62d4a396d5f3ef849673028c8bd56))
* **preview:** force-move the rolling tag so previews sort correctly ([#287](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/287)) ([6ff9880](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/6ff988023f86e2a0e5a2d33894b94f3707c02318))
* **racecast:** silence CodeQL dead-store on producer-name cache ([#326](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/326)) ([dc0f5c1](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/dc0f5c144709385a3c954801fdc5c2ee3657b64b))
* **relay:** debounce false CRITICAL feed-down health pings ([#280](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/280)) ([40a4289](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/40a42893cb2b195fd7721dc905041a07b445363f)), closes [#278](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/278)
* **relay:** escalating backoff + idle-after-N for dead stint serves ([#320](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/320)) ([dc453bc](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/dc453bc1647c927fd64193315f0eecc524ccb050))
* **relay:** probe the control port before startup work; show league in start log ([#319](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/319)) ([5a911ac](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/5a911acb230f7ba56b21cecbdae7aa2343827ee2))
* **security:** close code scanning alerts (response splitting + repeated import) ([#285](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/285)) ([04b0bcc](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/04b0bccd9c1c99e62a520b4dd4de524b2488f604))
* **takeover:** authorize /console/takeover/* by the step-up secret alone ([#312](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/312)) ([3e66592](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/3e665929d7221ca62e2ed8970298ab6288f85700))
* **ui:** drop stale OBS credentials from the Director Panel link ([#322](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/322)) ([4fab4bd](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/4fab4bd69ababacf6e7c83284bd6e3f1216ae42e))

## [1.0.1](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v1.0.0...v1.0.1) (2026-06-22)


### Bug Fixes

* **relay:** make the relay control port a true singleton across profiles ([#276](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/276)) ([eccb3ef](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/eccb3ef8fa80d82a9a2ce7bb96686546ea3df2b6)), closes [#273](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/273)
* **ui:** bust Control Center Assets gallery cache on profile switch ([#275](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/275)) ([64527b0](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/64527b0c5f3832550b1c8ae96a6c67c5d7c7de53)), closes [#274](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/274)

## [1.0.0](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v0.9.0...v1.0.0) (2026-06-22)


### Features

* **assets:** complete the HUD asset set — full country flags + canonical Lamborghini brand name ([#258](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/258)) ([f47c464](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/f47c464051eba10d4a529440b487caea8b60fe6f))
* **cockpit:** broadcast-graphics browser (list + open in new tab) ([#268](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/268)) ([a2d66e5](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/a2d66e5ff6dc00a1e38da0e8c6716fb713385760))
* **docs:** centralize the role cheat sheet on the onboarding decks ([#271](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/271)) ([56def65](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/56def65c731e8a74f7a0ac4a5f7857d752219fd7))
* **hud:** adopt the de-branded demo overlay as the base standard ([#260](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/260)) ([a581381](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/a581381949d18eac2f9d38cf31657688029b583c)), closes [#206](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/206)
* **init:** point the profile step at the demo profile for a smoke test ([#262](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/262)) ([ba68340](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ba68340361fb067220109a18ed90ac77842a0af4)), closes [#206](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/206)
* **profiles:** ship a directly-usable de-branded demo league + Sheet template docs ([#257](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/257)) ([be3845a](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/be3845ac927534aa6092ea1e93cbb593ae870a03))
* **slides:** onboarding slide decks + Director pilot ([#263](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/263)) ([17ece27](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/17ece27bb4e463dc9a9a7de5180ffc7aad7731fe))


### Miscellaneous Chores

* release 1.0.0 ([82fd6ab](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/82fd6abaea29e061b05481b5be7750fadfe57d21))

## [0.9.0](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v0.8.0...v0.9.0) (2026-06-21)


### Features

* **cli:** `racecast links` (Crew ∪ Schedule) + Crew Console ([#216](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/216) phase 5) ([#231](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/231)) ([cd2586e](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/cd2586e5044ab0de0ca5ee3bc6369362638fd8c0))
* **cli:** public Funnel mounts /console + `racecast funnel` command ([#216](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/216) phase 4) ([#230](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/230)) ([e998d4b](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/e998d4b3c817bfe5940692f8b9479297d57974c8))
* **console:** Companion Web Buttons over the Funnel (/console/buttons) ([#241](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/241)) ([81e3a05](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/81e3a0570cefd6ec7de515570adc998a890fc430))
* **console:** Discord OAuth login for /console + cockpit→console rename ([#242](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/242)) ([f751e76](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/f751e766b34dde8d8a565ee5c11da513e9509d51))
* **console:** distribute the shared console link from Crew Console (Copy / Post to Discord) ([#249](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/249)) ([89439e5](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/89439e597a5349ccb1937bb02f05aec076acd120))
* **console:** Race Control crew role — read-only monitoring desk ([#244](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/244)) ([#248](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/248)) ([7fe05c5](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/7fe05c554655af9f7202bcbc70bf0edd33fa5ead))
* **event:** producer takeover over the public Funnel ([#216](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/216)) ([#234](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/234)) ([7901eca](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/7901eca7d621b90ff982df0aa52daf0d461b22b5))
* **panel:** preview button on pending stream submissions ([#247](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/247)) ([48f892f](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/48f892f09e6d46f64b20bae1d7d18d037e18c663)), closes [#245](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/245)
* **panel:** relay-mediated OBS control — credential-free, Funnel-complete Director Panel ([#216](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/216)) ([#238](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/238)) ([5cc7333](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/5cc733310ba4e11ac1fc13f94c214a2ae19eb613))
* **relay:** /console auth gate + role-gated API mirror ([#216](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/216) phase 3a) ([#228](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/228)) ([d9c4cc5](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/d9c4cc5538d1ce9628ab61582dba832efc246bd7))
* **relay:** /console authorization policy ([#216](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/216) phase 2) ([#227](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/227)) ([3f62ed8](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/3f62ed8507e343c8732cd63b66ad57c290bd835a))
* **relay:** crew roster + role resolution ([#216](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/216) phase 1) ([#226](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/226)) ([e7c5f2e](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/e7c5f2e6fcf1ba0af1a1d3a971848654d978122a))
* **relay:** director→talent text-cue channel (IFB-lite) ([#243](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/243)) ([#246](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/246)) ([06fcd90](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/06fcd90a647baa66291dbc61187603908d737e7f))
* **relay:** role-adaptive /console pages + launcher ([#216](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/216) phase 3b) ([#229](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/229)) ([280d7ac](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/280d7acf89b9aee58221d4fc27e5ece56225672f))
* **ui:** Control Center crew editor for the Crew-tab roster ([#216](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/216)) ([#233](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/233)) ([7e7460a](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/7e7460a6691cbbf6d350f2e6e59dd406488e1c6b))
* **ui:** optional "stop event" on Control Center quit, waiting for completion ([#221](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/221)) ([1766287](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/176628700f163a891d84e9fef5592620cd9434d0)), closes [#218](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/218)
* **ui:** replace native confirm()/alert() with custom Control Center modals ([#224](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/224)) ([42a1cae](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/42a1cae4a1030fd34d759d3b07a8cdf3018e0c6f))


### Bug Fixes

* **logs:** keep timestamped logging through a blocked Windows log rotation ([#223](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/223)) ([152f80a](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/152f80a8db915c749b92dd6f786d511ecdfed871))
* **relay:** resolve py/mixed-returns in do_GET/do_POST (CodeQL) ([#232](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/232)) ([1bab505](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/1bab505aefce38121f7b70f7e9b0e93b7c064e09))
* **ui:** style Control Center event-title input (was browser default) ([#225](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/225)) ([37d7652](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/37d76526bb279c872bdbc2c57c0f7f35c325c9ca))
* **ui:** widen Crew editor actions column so Save/Delete fit the card ([#251](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/251)) ([27c50a6](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/27c50a6db0299a9f3813544c0208f892719b33a5))

## [0.8.0](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v0.7.0...v0.8.0) (2026-06-18)


### Features

* **cockpit:** Commentator Cockpit — talent monitor, tally, chat & timer ([#191](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/191)) ([75dafc6](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/75dafc6c000ceb884804f4cb2150825835e4c3eb))
* **cockpit:** commentator stream-link submission with director approval ([#202](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/202)) ([c429bfe](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/c429bfeda9285b64801e81f94fb5f923cfeb23de)), closes [#193](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/193)
* **cockpit:** Discord note (no [@here](https://github.com/here)) when a stream link is approved ([#205](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/205)) ([c9cf02d](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/c9cf02db92f410416a7476680549236103fa4ef9))
* **cockpit:** zero-config — remove the enable flag, auto-provision the secret ([#215](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/215)) ([07db52b](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/07db52b89121308078f2e7f21623fc153120e9e5))
* **e2e:** drive the harness against the frozen binary (binary-only bug guard) ([#212](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/212)) ([f9da5f5](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/f9da5f5b098db99bdab918007a56eea73d0b2842))
* **e2e:** e2e/regression harness — drive relay + cockpit + Control Center headlessly ([#208](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/208)) ([007fa33](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/007fa332ab6147d045b57790db3dc72a718b7667))
* free-text event title across Director Panel, Cockpit & Discord ([#209](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/209)) ([c97b63c](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/c97b63c29c07d13e35c7129ec1ac615661b491ca)), closes [#207](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/207)
* **logs:** timestamps, daily rotation + 7-day cleanup, archive browsing, OBS/Companion/Tailscale sources, and an aggregated live view ([#217](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/217)) ([3b4626e](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/3b4626e1f3f66da06911413f54895e1894b6ddb0))
* **ui:** "Copy internal link" option in the Control Center Cockpit view ([#213](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/213)) ([106bed1](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/106bed131f66b98683d481cb507da2d0c029692b))
* **ui:** editable event title on the Control Center Home view ([#207](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/207)) ([#210](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/210)) ([da02a74](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/da02a7490bff2ab226df4a2e1722deb4b7e8711b))


### Bug Fixes

* **binary:** bundle src/cockpit/ so /cockpit loads in frozen builds ([#211](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/211)) ([035cb26](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/035cb268f94c233229b85a5f0c9e2127302204ad))
* **cockpit:** tear down the funnel with `funnel reset` ([#201](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/201)) ([7c2806a](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/7c2806abbd49ee364b8e21b8ca6e6a127fe816e9)), closes [#200](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/200)
* **logs:** close tail_merged handles via `with open()` (CodeQL py/file-not-closed) ([#220](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/220)) ([8337557](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/8337557c04775d9f921e2e8c226fe135fca897f3))
* **logs:** resolve CodeQL alerts from [#217](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/217)'s tail_merged + close the gate gap ([#219](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/219)) ([c45abf7](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/c45abf7c65f284347b4f7bc72aae30fcfffabd7d))
* **panel:** clear only the URL in the schedule editor, keeping streamer + stint ([#203](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/203)) ([ec6fe42](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ec6fe4298f89552a583a35775a9b1bb5dbbeb493))
* **security:** resolve open code-scanning alerts + add procedure-return lint guard ([#204](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/204)) ([1945134](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/1945134e4f8523237f738262498cc7b9916017ce))

## [0.7.0](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v0.6.0...v0.7.0) (2026-06-16)


### Features

* **event:** one-command producer takeover ([#189](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/189)) ([594f5cb](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/594f5cb4c38a0e723493cd17f759e1ee52a49ef1))
* **event:** pre-flight gate before event start bring-up ([#185](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/185)) ([32e8431](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/32e8431fcd4c88e1f0047ef1b4cb2395e6bda68d))
* **panel:** add a "D" favicon to the director panel ([#194](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/194)) ([8527f2e](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/8527f2e311dcaf549bd520c5ee3e185a3ab663fd))
* **panel:** live preview multiview in the director panel ([#190](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/190)) ([0e3bed4](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/0e3bed42a6e9323f9b7644ec77862589ce4e069d))
* **relay:** [@here-ping](https://github.com/here-ping) the crew on every Discord health change ([#196](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/196)) ([af37e2b](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/af37e2bb321ed4dbf9668b318bd68112baedddc0))
* **relay:** feed-down alert when a live feed drops unexpectedly ([#186](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/186)) ([ab05810](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ab058108fce2c207668dac1ee46373b4bb6a148b))
* **relay:** live health heartbeat with Discord alerts ([#188](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/188)) ([0011833](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/0011833362074eb9645aa9502922e360cafe44f9))


### Bug Fixes

* **relay:** send a User-Agent so Discord health alerts are not 403'd ([#195](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/195)) ([e3fbed5](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/e3fbed579bee44fc40711c2a66e3521bd5dd4865))

## [0.6.0](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v0.5.0...v0.6.0) (2026-06-16)


### Features

* **profile:** open the league Google Sheet from CLI + Control Center ([#183](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/183)) ([8153469](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/8153469df21046b363037d609faa4029c9636f62))


### Bug Fixes

* **companion:** scrub _MEIPASS off LD_LIBRARY_PATH for bare systemctl in frozen binary ([#180](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/180)) ([9b274cc](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/9b274ccf9fb5a17239c944658eeff7831e01e7b5))

## [0.5.0](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v0.4.0...v0.5.0) (2026-06-16)


### Features

* bandwidth speed test option (CLI + Control Center) — closes [#131](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/131) ([#160](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/160)) ([1290787](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/1290787a0feeb881dab1d91f2b3d9367de6420d6))
* **companion:** control the companion-pi systemd service on native Linux ([#174](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/174)) ([bd3a843](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/bd3a8430ba79e654141d28f1e9d64ae01726a4a5))
* **install-tools:** sudo apt + auto-install deno on Linux ([#163](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/163)) ([4916402](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/491640224bc306cd82a024a804d1c8a09fae1af1))
* **obs-browser:** build & install the Browser Source plugin from source on Linux ([#177](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/177)) ([6d40604](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/6d40604114901e72ae5cce96b25cbab41849ed82))
* **obs:** Discord-web browser audio fallback for Linux without native Discord ([#179](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/179)) ([3837f1d](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/3837f1d339c85208c3ac0a4b9eb03dc8bcf93c88))
* **overlay:** label splitscreen feeds CURRENT/NEXT ([#129](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/129)) ([#156](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/156)) ([615b9b5](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/615b9b51935c84d2cf049e9a1696edde91225b9c))
* **overlay:** POV box name + relay-driven PiP toggle ([#158](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/158)) ([a2e46ab](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/a2e46ab4fd3d4af84e00a5a5aa17dce88b270880))
* **overlay:** standard properties for all builder slots ([#176](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/176)) ([1def62b](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/1def62b486e7ed9c4d2617517e0361f7af743558))
* **release:** build ARM64 Linux binaries ([#161](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/161)) ([fe2b828](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/fe2b828c081ef7dabf5ccef59f3ffc082f12ff77))


### Bug Fixes

* **frozen:** sanitize subprocess env for external tools (LD_LIBRARY_PATH leak) ([#165](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/165)) ([497c3a2](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/497c3a2431d0ba746807b228f11f7b3af8246fa2))
* **frozen:** strip all _MEIPASS dirs from the external-tool spawn path ([#166](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/166)) ([1252e78](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/1252e78b19e4dcbe49944246e422bd804cc77673))
* **install-apps:** clean env for vendor scripts + skip Discord on ARM64 Linux ([#168](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/168)) ([01d616e](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/01d616e569d2c58b919218a78809f2206aee5f86))
* **install-apps:** send a real User-Agent for vendor downloads (Discord 403) ([#167](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/167)) ([8e7eaeb](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/8e7eaebfa91dfd96294fe06a411cd62772974df0))
* **panel:** style schedule + qualifying streamer dropdowns like the HUD section ([#154](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/154)) ([444d235](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/444d2356bd6c149adaf46b698d841e2bc8875954)), closes [#152](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/152)
* **preflight:** don't blame Sheet sharing for a network timeout ([#169](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/169)) ([0f88f2f](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/0f88f2ff83d42bf2f240a16e5203ad1d06d044d8))
* **racecast:** consistent returns in companion_start/stop (py/mixed-returns) ([#178](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/178)) ([f36ca2e](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/f36ca2e1c1a00f23adc111851456d2ed2ccf5ef7))
* **tailscale:** correct Linux UX — no GUI app, first login is `sudo tailscale up` ([#170](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/170)) ([e1c66f1](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/e1c66f1bf2eefd7b5fa38f15591214385a8ce066))
* **tailscale:** Linux operator hint + document the Linux first-login ([#171](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/171)) ([d3cdb06](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/d3cdb06e7af8007734a2891f3d3c5a4a592e2b36))
* **ui:** refresh asset gallery on profile switch/import ([#164](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/164)) ([6c23129](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/6c2312945aec75f238efd328c8b3819208d09b39)), closes [#162](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/162)

## [0.4.0](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v0.3.0...v0.4.0) (2026-06-14)


### Features

* **fonts:** bundle curated overlay fonts into builds, auto-seed on start ([#132](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/132)) ([bc2a916](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/bc2a91655364e7f5b29bfd4bed6876c140868f51))
* **overlay:** editable timer position, split team slots, slot picker, POV box ([#146](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/146)) ([dbeef73](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/dbeef7368f4e5181cf40cc2fb34d8b63a9be6e5d))
* **overlay:** merge race timer into HUD, POV frame, property prefill ([#153](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/153)) ([ed27bbf](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ed27bbfa360926d783b580873e3d81e94f65a160))
* **relay:** qualifying mode — separate tab served on Feed A ([#127](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/127)) ([02263ee](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/02263ee46448abf2942217b49edb87f4d91cf388)), closes [#124](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/124)
* **relay:** schedule-driven HUD stint & streamer on handover ([#125](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/125)) ([cc4695b](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/cc4695b370bafbab9cbc83d0ba1f941db20867b3)), closes [#112](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/112)
* **relay:** show pre-planned stints (blank URL) in the Director Panel ([#148](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/148)) ([e7da64d](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/e7da64df86f4e011e687812b98655ffd07efbfe4)), closes [#137](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/137)
* **streams:** add a freeport recovery action for the feed ports ([#142](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/142)) ([9c9a038](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/9c9a0384b00bfdc6d88c8c8c87c5d97dcbd3d860))
* **ui:** visual overlay builder for league overlays ([#114](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/114)) ([#128](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/128)) ([cf05ebf](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/cf05ebf164aa11ffddc034f9f9d19476b44c85b1))


### Bug Fixes

* **lint:** enforce CodeQL py/empty-except locally; comment 5 silent swallows ([#150](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/150)) ([2f97cea](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/2f97cea1062c09f4e3b8185288cafa9d50ba18bd))
* **panel:** style the Qualifying section like the Schedule section ([#144](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/144)) ([4475729](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/4475729e574e465a21de8072fe035547b3461436)), closes [#134](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/134)
* **relay:** surface an immediate feed bind failure into /status last_error ([#147](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/147)) ([1f106de](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/1f106de9fc2dabeab6fc478e371a46d9d98c0b85)), closes [#143](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/143)
* **ui:** font library rows show one self-rendered preview, no overlap ([#149](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/149)) ([e84a3ed](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/e84a3ed19e123f7d3d2c2da34073d5fd0f2cb0fc)), closes [#145](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/145)

## [0.3.0](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v0.2.0...v0.3.0) (2026-06-13)


### Features

* Twitch parity across relay and static mode ([#105](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/105)) ([13c4c0e](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/13c4c0e276dda31242458f7d71971b4be9f32c5e))


### Bug Fixes

* **services:** verify process identity before kill ([#118](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/118)) ([a0e360e](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/a0e360e2d696a64792d8e56561d7812a8dfa30c4))
* **ui:** render release notes as plaintext + add CSP ([#117](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/117)) ([85b498d](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/85b498d63cfe9afe8c48324dadfa7f86ecd0e35b))
* **ui:** restrict machine .env editor to RACECAST_ keys ([#120](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/120)) ([7ccef1f](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/7ccef1f748ece8c5b6c2c86826d8558a91995ba5))
* **update:** filter tar symlinks + cap decompression ([#116](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/116)) ([b6ac332](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/b6ac33221b6864b1b2817ceeebecb9aeea5f266a))

## [0.2.0](https://github.com/jegr78/gt-endurance-racing-broadcast/compare/v0.1.0...v0.2.0) (2026-06-13)


### Features

* **chat:** crew chat in the director panel ([#72](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/72)) ([8806c44](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/8806c44d4d01eed602adda0c6558decc63b97b8e))
* **hud:** HUD design preview — overlay over a GT backdrop ([#85](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/85)) ([#90](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/90)) ([8253989](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/82539894e8ad73d182359dd7ae2ca9a2326c7b5c))
* **install-apps:** show installed app versions (CLI + Control Center) ([#97](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/97)) ([2c8c189](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/2c8c189a61ea8423c38f6668c9d58f88293f0acb))
* **panel:** persistent right-column chat on desktop + styled Send ([#82](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/82)) ([#89](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/89)) ([c79c471](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/c79c471df23c25a3d1da38e44df8f8715c608c00))
* per-league overlay identity — team name/number split + panel Top-3 ([#80](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/80)) and look backup/restore ([#81](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/81)) ([#86](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/86)) ([61b2529](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/61b25298c2f56e9c0c50c03339898e711da62e46))
* **profile:** export/import a whole league profile (producer onboarding) ([#93](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/93)) ([800903c](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/800903c537d2ad8c1b80b4a7e68d2220e600126c))


### Bug Fixes

* **install-apps:** don't fail --update on apps installed outside Homebrew ([#96](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/96)) ([e6d0174](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/e6d0174243f8f97d328aa4d56c04e5ea3988c9e0)), closes [#92](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/92)
* **panel:** write Top-3 teams to the Setup tab, not the Overlay tab ([#95](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/95)) ([7c749ae](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/7c749aeaff290c57a0fc5e4a3d0db0422bfe4922))
* **relay:** clear Race Control on the /next handover cut ([#107](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/107)) ([89ebb35](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/89ebb35a48f50f8ecd61f9bbe1d23aeb3a3e3cbc))
* **relay:** live OBS-reachability probe in /status (no stale 'OBS NOT REACHABLE' banner) ([#94](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/94)) ([ec7031e](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ec7031ed08da98670e1a6c6eba7e1ca79f80d24b))
* **relay:** make the loopback bind mandatory — no silent split-brain ([#84](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/84)) ([#87](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/87)) ([d8fe085](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/d8fe08523e72d335a29e86e4e41cdb5b6b964c35))
* **relay:** no visible console window when starting the daemon on Windows ([#110](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/110)) ([e77442f](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/e77442f27e3436d64f99695002137d27c614532a))
* **security:** close CSRF→RCE, update integrity, SSRF + arg-injection (review [#1](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/1)–[#4](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/4)) ([#106](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/106)) ([befefbd](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/befefbd6d8c8cde564e4a8aaeabfb326652d0556))
* **security:** document the two best-effort empty-except blocks (CodeQL) ([#79](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/79)) ([a58cc13](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/a58cc137290dafe6d982d17cdcad6cf1fc2757cb))
* **ui:** offer updates on frozen preview/dev builds in the Control Center ([#75](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/75)) ([69a5f6f](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/69a5f6f583aa7bd68aa53f7f82779d99985f4a07))
* **ui:** open the Director panel on the Tailscale host when available ([#83](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/83)) ([#88](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/88)) ([db0418e](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/db0418ed9276f71317800733f721595042416583))
* **ui:** refresh active-profile env in Control Center preflight/asset checks ([#108](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/108)) ([b47ce33](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/b47ce33e7cf6b461337c1af75bb07cdf958436f9))
* **ui:** suppress Windows console flash from in-process probes ([#109](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/109)) ([95e5329](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/95e5329cb41ce4fa7d4228d1a3b7eb1adbb4558c))
* **update:** self-update can replace the running Control Center on Windows ([#111](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/111)) ([32e001a](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/32e001a7b708d5ccec41cae8779dd65addafb7aa))

## 0.1.0 (2026-06-11)


### Features

* **build:** embed the racecast app icon in the binaries ([#58](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/58)) ([#67](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/67)) ([4c25fc8](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/4c25fc85bc84bbc8e099ee3e45ea033e456e1636))
* **ui:** add a racecast favicon for the Control Center ([#57](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/57)) ([#66](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/66)) ([ebbd931](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ebbd931df45989036dae66dd14f54257cd9ba6a5))
* **ui:** remove the monogram badge from the Control Center header ([#69](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/69)) ([f2cd3e1](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/f2cd3e179c3df978bf44e4e96b4902437d3b0aca))
* **ui:** show the active league logo in the Control Center header ([#60](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/60)) ([bfc09b7](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/bfc09b723f71ef07297a6728e085ba1cacc2cc62))


### Bug Fixes

* **docs:** drop the stale "v4 setup" version from the cheat sheet ([#56](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/56)) ([#65](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/65)) ([ad75a99](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ad75a99ed6ec0c72ec01df6c6009cab1669d260c))
* **ui:** inject active-profile env in the windowed launcher ([#54](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/54)) ([#63](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/63)) ([ee8c45a](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ee8c45ac2fe9da958981a57e28993ba91e1340ae))
* **ui:** resolve asset-serving root live per request, not at startup ([#55](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/55)) ([#64](https://github.com/jegr78/gt-endurance-racing-broadcast/issues/64)) ([ff3413b](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/ff3413bf35335648b556727502995af3ff2dac86))


### Miscellaneous Chores

* pin the next release to 0.1.0 ([94a4148](https://github.com/jegr78/gt-endurance-racing-broadcast/commit/94a414871a3c73356f1e9a3131595520f6c5aa42))

## Changelog

<!-- Maintained by release-please. The first 0.1.0 entry is written by the bot
     on the first release after the version baseline reset. Earlier history
     (the IRO line and 1.x/2.0.0) lives in docs/CHANGELOG-archive.md. -->
