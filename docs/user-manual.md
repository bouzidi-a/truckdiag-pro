# TruckDiag Pro — User manual

*English below, français ci-dessous.*

---

## English

TruckDiag Pro is an **offline, diagnostics-only** tool for heavy trucks that speak SAE J1939. It **reads** —
faults, live data, the network — and helps you work through a job. It **never writes to the vehicle**: it does not
flash or program ECUs, clear faults automatically, or send anything to a real truck (listen-only).

### 1. Connecting to a truck

1. Plug a supported adapter (PCAN-USB, Kvaser or Vector, in hardware listen-only mode) into the truck's diagnostic
   connector with the right adapter cable. See [connectors.md](connectors.md) and
   [hardware-setup.md](hardware-setup.md).
2. Open **Connection**. The connection wizard is passive: it detects the bitrate and lists the ECUs it hears, and
   runs the connector test (pin voltages, CAN levels) — all without transmitting.
3. Deutsch pins A/B are battery ground/positive; never used to power the interface. OEM-specific pins and
   locations are shown as *"verify with OEM wiring diagram"* until you confirm them.

### 2. The screens

- **Dashboard** — the key live values at a glance, with the current mode (simulation / listen-only).
- **Connection** — the wizard, connector test and bitrate detection.
- **Vehicle profile** — what to expect on a truck family (ECUs, connector, parameters, workflows). Every OEM fact
  carries a verification badge; you confirm and edit them ([profiles.md](profiles.md)).
- **Fault codes** — active (DM1) and previously active (DM2) faults, grouped and explained with their source. A
  fault code shows *what the ECU reported* and what to test next — it never says a part is defective. *Test this
  circuit* opens the circuit assistant for that fault.
- **Live data / Graphs** — decoded values with units and status; record and export (CSV/JSON) for later.
- **Circuit assistant** — a step-by-step electrical test of a sensor or actuator; enter your meter readings and
  get a cautious summary into the session ([circuit_templates.md](circuit_templates.md)).
- **Air/brake assistant** — pneumatic and brake checks behind a safety checklist that must be confirmed first; the
  spec warning is always shown ([air_brake.md](air_brake.md)).
- **Session workspace** — a vehicle visit: the guided workflow, the test plan, measurements, repairs and the
  before/after scan comparison.
- **Reports** — one-click PDF (EN or FR), searchable by VIN, date, technician, fault code or complaint
  ([reports.md](reports.md)).
- **Settings** — language, theme, workshop identity (for the report header), pressure unit, data folder.
- **Learning** — training scenarios on the simulator; always marked as training, never mixed with a real truck.

### 3. A full session

1. In **Session workspace**, create the vehicle (VIN, make/model) and start a session (complaint, conditions).
2. Connect to the truck; **save the original scan** (this must be done before any fault memory could be cleared).
3. Read the faults; build the **test plan** from them. Use the **circuit** and **air/brake** assistants to take
   measurements — they are recorded in the session.
4. Do the repair; record parts and work.
5. **Save the post-repair scan**; the comparison shows what was cleared, new or still present.
6. In **Reports**, fill your workshop identity in Settings, then **Generate** the PDF and print it.

### 4. Safety

The app is listen-only on a real truck. Before any air/brake procedure, confirm the safety checklist (it expires
after 30 minutes). Read [safety-and-legal.md](safety-and-legal.md).

---

## Français

TruckDiag Pro est un outil **hors-ligne, de diagnostic uniquement** pour poids lourds en SAE J1939. Il **lit** —
défauts, données en direct, réseau — et vous aide à mener une intervention. Il **n'écrit jamais dans le
véhicule** : pas de reprogrammation de calculateur, pas d'effacement automatique, rien n'est envoyé à un camion
réel (écoute seule).

### 1. Se connecter à un camion

1. Branchez un adaptateur pris en charge (PCAN-USB, Kvaser ou Vector, en mode écoute seule matériel) sur la prise
   de diagnostic avec le bon câble adaptateur. Voir [connectors.md](connectors.md) et
   [hardware-setup.md](hardware-setup.md).
2. Ouvrez **Connexion**. L'assistant est passif : il détecte le débit, liste les calculateurs entendus et exécute
   le test du connecteur (tensions, niveaux CAN) — sans jamais émettre.
3. Les broches A/B Deutsch sont la masse/le plus batterie ; jamais utilisées pour alimenter l'interface. Les
   broches et emplacements propres au constructeur sont affichés « à vérifier sur le schéma constructeur » tant que
   vous ne les avez pas confirmés.

### 2. Les écrans

- **Tableau de bord** — les valeurs clés en direct et le mode courant (simulation / écoute seule).
- **Connexion** — l'assistant, le test du connecteur, la détection du débit.
- **Profil véhicule** — ce qu'on attend d'une famille de camion (calculateurs, connecteur, paramètres, déroulés) ;
  chaque fait OEM porte un indicateur de vérification, à confirmer et modifier.
- **Codes défaut** — défauts actifs (DM1) et précédemment actifs (DM2), groupés et expliqués avec leur source. Un
  code indique *ce que le calculateur a signalé* et quoi contrôler ensuite — jamais qu'une pièce est en cause.
  « Tester ce circuit » ouvre l'assistant de circuit pour ce défaut.
- **Données en direct / Graphiques** — valeurs décodées avec unités et état ; enregistrement et export (CSV/JSON).
- **Assistant de circuit** — test électrique pas à pas d'un capteur ou actionneur ; saisissez vos relevés et
  obtenez un résumé prudent dans la session.
- **Assistant air/frein** — contrôles pneumatiques et de freinage derrière une liste de sécurité à confirmer ;
  l'avertissement est toujours affiché.
- **Espace session** — une intervention : déroulé guidé, plan de test, mesures, réparations et comparaison
  avant/après.
- **Rapports** — PDF en un clic (EN ou FR), recherchable par VIN, date, technicien, code défaut ou réclamation.
- **Paramètres** — langue, thème, identité de l'atelier (en-tête du rapport), unité de pression, dossier de
  données.
- **Apprentissage** — scénarios de formation sur le simulateur ; toujours marqués « formation », jamais mélangés
  avec un vrai camion.

### 3. Une intervention complète

1. Dans **Espace session**, créez le véhicule (VIN, marque/modèle) et démarrez une session (réclamation,
   conditions).
2. Connectez-vous au camion ; **enregistrez le scan d'origine** (obligatoire avant tout effacement éventuel).
3. Lisez les défauts ; construisez le **plan de test**. Utilisez les assistants **circuit** et **air/frein** pour
   prendre des mesures — elles sont enregistrées dans la session.
4. Faites la réparation ; notez les pièces et le travail.
5. **Enregistrez le scan après réparation** ; la comparaison montre ce qui est effacé, nouveau ou toujours présent.
6. Dans **Rapports**, renseignez l'identité de l'atelier dans Paramètres, puis **Générez** le PDF et imprimez-le.

### 4. Sécurité

L'application est en écoute seule sur un camion réel. Avant toute procédure air/frein, confirmez la liste de
sécurité (elle expire après 30 minutes). Lisez [safety-and-legal.md](safety-and-legal.md).
