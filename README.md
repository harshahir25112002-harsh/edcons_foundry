# EDCONS Foundry

A lean foundry flow for **ERPNext v16**, built for EDCONS (MKS) Castings (ductile and grey iron castings).

Standard ERPNext does buying, selling, stock, quality inspection, NCR, payroll and accounts. This app adds only what ERPNext does not have: **8 foundry screens** (16 doctypes counting their tables and the activity log, down from 63 in v1). Every screen opens the next one, and every foundry document posts its own Stock Entries.

```
Material Request (auto) → Purchase Order → Purchase Receipt + QC (accept / reject) → Purchase Invoice → Payment
Sales Order (marking A/B/C, customer metal) → pattern reserved or requested → customer metal receipt + QC
  → Plan Production (marking + pattern per line, foundry check) → Work Orders (made for you)
  → Sand Preparation + Moulding Entry (mould inspection, labour)
  → Foundry Heat: charge → melt → spectro / Heat QC (alloy + retest) → pour → Casting Lots (made for you)
  → Casting Lot: shakeout → finishing steps → test bar + load test + final QC → pack (QR labels)
  → Delivery Note (lots picked) → Sales Invoice (+ pattern cost − customer metal) → Payment
  → Labour Register → contractor bills / Additional Salary · nightly heat closing · profitability
```

## Install

```bash
cd frappe-bench
bench get-app https://github.com/harshahir25112002-harsh/edcons_foundry
bench --site yoursite install-app edcons_foundry
bench --site yoursite migrate
```

ERPNext must be installed first; HRMS is optional (needed only to pay employees' piece rates through payroll). When the setup wizard is done, the app creates by itself:

- **Stores:** Raw Material Store, Rejected Material Store, Customer Material Store (group), Melting Shop, WIP - Castings, Finished Goods Store, Foundry Return Yard
- **Items:** LIQUID METAL DI / CI, DI / CI RETURN, FOUNDRY SCRAP, NEW SAND, BENTONITE, COAL DUST, PATTERN CHARGES, LABOUR CHARGES (with HSN / SAC codes [ASSUMED])
- **Furnaces:** Workstations IF-1000, IF-400, Cupola (ticked Is Furnace)
- **Metal grades** GJS-500-7, GJS-400-15, FG 260 and **25 casting defects** [ASSUMED limits; QA to confirm]
- **Labour rates** per job (piece / kg / hour / day) [ASSUMED rates]
- the role **Foundry Supervisor**, the Quality Procedure for load-test NCRs and, with HRMS, the salary component **Foundry Piece Rate**
- one desktop icon, **EDCONS Foundry**, opening the Foundry workspace

On first install it also turns on ERPNext auto re-order and allows 20% over-production on Work Orders [ASSUMED]. If the company did not exist yet, open **Foundry Settings → Create Missing Masters** (safe to repeat).

### Upgrading from v1 (63 doctypes)

`bench migrate` removes the old doctypes, reports, print formats, pages and custom fields. Data tables of removed doctypes stay in the database. v1 is kept at the git tag `v1-full-63-doctypes`.

## Screens

| Screen | For |
|---|---|
| Foundry Settings | stores, items, standards, quality rules, sand limits, labour rates |
| Metal Grade, Casting Defect | grade limits; defect list |
| Foundry Pattern | pattern register: reserved / requested, cost recovery, castings made |
| Sand Preparation | sand batches of a shift with QC; issues new sand and additives |
| Moulding Entry | moulds made / rejected per Work Order, moulder, labour |
| Foundry Heat | charge, melting, spectro + Heat QC, pouring, test bar, heat closing |
| Casting Lot | heat × Work Order: shakeout, finishing, final testing, packing, dispatch, cost |

### Production Plan and Work Order, without BOMs

Planning uses ERPNext's own **Production Plan** and **Work Order**: Sales Order → **Foundry → Plan Production** makes the plan with one line per order line (marking and pattern filled). The planner changes the qty or the pattern of a line when the plan differs from the order, then submits; the Work Orders are made and submitted. ERPNext cannot save these without a BOM, so the system keeps a one-line BOM per casting **in the background**: nobody makes, opens or edits it, and the BOM fields, sub-assembly, material planning, operations and job card parts are hidden on these screens (standard Property Setters, undo in Customize Form). The BOM decides no cost or stock: the metal really used comes from the heat at shakeout. A casting Work Order has no Start / Finish: castings come into stock at shakeout on the Casting Lot, and the Work Order shows moulds approved / poured / waiting and good / approved castings, with buttons to the Moulding Entry, lots, pattern, plan and Sales Order.

Reports: **Lot Tracker, Heat Yield and Variance, Foundry Profitability, Rejection Analysis, Labour Register**. Print formats: **Casting Lot Label** (bin tag / packing label with QR) and **Casting Lot Certificate**. The **Foundry Command Centre** page shows the whole flow with live counts; each card opens its list.

## Guides

- [docs/EDCONS_Foundry_Simple_Guide_Purchase_to_Sales.pdf](docs/EDCONS_Foundry_Simple_Guide_Purchase_to_Sales.pdf): every step in order, in simple English: what to enter, what the system does, who does what, and the messages that stop you.
- [docs/EDCONS_Foundry_Standard_vs_Custom_Doctypes.pdf](docs/EDCONS_Foundry_Standard_vs_Custom_Doctypes.pdf): which screens are standard ERPNext and which are ours, and what replaced the v1 doctypes.

## Demo data (test site only)

```bash
bench --site demo.local execute edcons_foundry.demo.make_demo_data
```

Or **Foundry Settings → Setup → Load Demo Data**, which runs in the background and pops up the OK / FAIL list with the reason under each FAIL (full details also go to Error Log). The demo walks the whole flow:

- pig iron bought with incoming QC (200 kg rejected)
- three Sales Orders: markings A/B, a customer who sends their own metal, and a casting with no pattern (pattern request → made → reserved)
- Plan Production → Work Orders, then sand, moulding, and five heats over three days (one fails the first spectro test, gets Fe-Si and passes)
- lots through shakeout, finishing (remelt / scrap rejects), test bar and final QC; one load test fails (lot blocked + NCR)
- packing, Delivery Notes with lots picked, Sales Invoices with pattern charges and the customer metal adjustment
- labour verified and paid through contractor bills; one heat left waiting for QC

## Scheduled jobs

- **Nightly:** heat yield and variance are refreshed; a heat closes when all its lots have passed final QC.
- **22:00:** daily summary e-mail (recipients in Foundry Settings).
- **Weekly:** rejection alert by worker, step and defect above the alert %.

## License

MIT
