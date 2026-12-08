# EDCONS Foundry

Foundry management for **ERPNext v16**, built for EDCONS (MKS) Castings Pvt Ltd (ductile and grey iron castings).

Standard ERPNext runs buying, stock, selling and accounts. This app adds the foundry floor on top and links into it: every foundry document posts its own Stock Entries, so stock and costing stay right without anyone keying them in twice.

## Install

```bash
cd frappe-bench
bench get-app /path/to/edcons_foundry        # or the git URL
bench --site yoursite install-app edcons_foundry
bench build --app edcons_foundry             # bundles ECharts for the Command Centre
bench --site yoursite migrate
```

ERPNext must be installed first. When it is installed and the setup wizard has been completed, the app creates the following by itself:

- **Warehouses:** Raw Material Store, Consumable and Spares Store, Foundry Return Yard, WIP - Cast Rough, WIP - Unfinished, Finished Goods Store
- **Return-metal items:** DI / CI / MS / Others RETURN
- **Item groups:** a cleaned version of the groups in the client's Tally export
- **Metal grades:** GJS-500-7, GJS-400-15 and FG 260, with chemistry, mechanical and temperature limits [ASSUMED values; QA to confirm]
- **Furnaces:** IF-1000, IF-400 and Cupola
- **Casting defects:** 25 standard defects
- **Sand specifications:** PR 46 and PR 32 limits
- **Inoculation chart:** PR 47
- **Checklist templates:**
  - the FM daily checklist (PR 31)
  - a preventive-maintenance template for each of the 21 machines in PR 24, with the client's own tasks

It also:

- adds one desktop icon, **EDCONS Foundry**, which opens the Foundry workspace (every form, report and the Command Centre on one page). The duplicate icon Frappe v16 generates for the workspace is hidden.
- fills a missing **HSN/SAC code** on foundry items, which India Compliance requires (castings 73251000, pig iron 72011000, CI/DI return 72041000, and so on) [ASSUMED; confirm with the accountant]. The same hook runs whenever an item is saved. A code someone has entered is never changed.

If the company did not exist yet at install time, open **Foundry Settings → Create Missing Masters**. That runs the same setup again, and it is safe to repeat.

## User guide

[docs/EDCONS_Foundry_User_Guide_and_Test_Script.pdf](docs/EDCONS_Foundry_User_Guide_and_Test_Script.pdf):

- **Part 1, user guide:** every screen in flow order, with its meaning and a worked example that matches the demo data.
- **Part 2, test script:** exact entries to type on a test site (one casting from the furnace to the invoice, then lab, maintenance, reports and cancelling), each with the result it must give.

## Demo data (test site only)

```bash
bench --site demo.local execute edcons_foundry.demo.make_demo_data
```

You can also use **Foundry Settings → Setup → Load Demo Data**, which runs in the background and pops up the OK/FAIL list when it is done. Failed steps are also saved in Error Log.

The demo creates about 9 working days of history. It enters and submits each document as a user would, so every automation really runs. It creates:

- **Masters:** demo items (raw materials and 5 castings), 3 customers, a supplier, moulders, patterns and machines
- **Opening stock**
- **Buying:** Purchase Order → Purchase Receipt for pig iron, and a Material Request
- **Sales:** Sales Orders
- **Each day:**
  - 2 induction heats
  - sand mix log
  - production report
  - shot blast
  - first line inspection
  - finishing
  - spectro
  - meter reading
- **Dispatch:** two dispatches with a Load Test Certificate, Delivery Note and Sales Invoice
- **One-off records:**
  - a cupola heat
  - moulding, hand moulding, labour, pouring, weight, grinding and visual records
  - tensile, microstructure, sand test, pattern inspection and calibration
  - PM plans and jobs
  - a breakdown with spares
  - daily checklist
  - weekly maintenance book
  - shot blast wear log
- **Today:** one heat is still being charged (draft), so the Command Centre shows work in progress.

The script prints OK or FAIL for each step; a failed step does not stop the rest. It will not run twice unless you pass `force=1`. Do not load it on the live company site.

## Flow and what happens automatically

| You submit | The system does |
|---|---|
| **Foundry Heat** (charge, temperatures, chemistry) | Issues the charge from the RM Store. Sets the metal cost per kg. Checks chemistry and temperature against the grade and alerts QC if they are off. Moves the furnace lining count on. |
| **Foundry Production Report** (item, moulder and nos per heat) | Receives good castings into WIP-Cast, valued at heat cost/kg × book weight. Receives runners and risers into the Return Yard. Records knockout rejections. Writes FAR, yield, rejection and return metal back to each heat. Updates the pattern count. |
| **Shot Blast Log** (*Get Castings Waiting*) | Moves the heats to *Shot Blasted*. |
| **First Line Inspection** (*Get Castings Pending*; the A–J columns calculate themselves) | Transfers good pieces WIP-Cast → WIP-Unfinished. Books rejections. Raises an alert when rejection is over the limit. |
| **Finishing Inspection** (*Get Unfinished Stock*; the Z, A–J columns calculate themselves) | Transfers finished pieces to Finished Goods. Books rejections. |
| **Casting Rejection** (created for you by the documents above) | Converts the rejected pieces into return metal (Repack), so they go back into the next charge. |
| **Delivery Note** (standard) | Marks the heats *Dispatched* and links the Load Test certificate. |
| **Sand Mix Batch Log** | Checks each batch against PR 46 / PR 32. Issues bentonite, coal dust and new sand. Alerts when batches are out of spec. |
| **Spectro / Microstructure / Tensile** | Copies the chemistry to the heat and checks pass/fail against the grade. |
| **Meter Reading** | Takes the previous reading and counts the heats of the day to give kWh per tonne, then alerts above the target. |
| **Breakdown Log** | Raises an alert at once. Works out downtime and issues the spares. |
| **PM Plan** | Each day, PM Jobs are created when tasks fall due. Jobs not done are marked overdue. |

Scheduled jobs also run on their own:

- calibration reminders
- a weekly moulder-rejection alert
- the 22:00 day summary email (recipients are set in Foundry Settings)

Cancelling any foundry document cancels everything it created, and puts the heat back on the stage its remaining documents prove.

## Screens

- **Foundry Command Centre** (`/app/foundry-command-centre`). It follows the desk theme (Light, Dark, or Automatic, which uses the computer's setting) and redraws as soon as the theme changes. It has these parts:
  - a KPI strip with 14-day trends
  - the plant flow drawing, with every live heat as a chip at its stage and a live number at each station
  - stages bar
  - 8 interactive charts, each of which drills into a report
  - report cards
  - automation rules with how many times each fired today
  - a realtime activity feed
- **Foundry workspace:** shortcuts and cards for every document and report.
- **Reports:**
  - Daily Melt and Cost (days expand into heats)
  - Melting Charge Summary (PR 9; flags impossible yields)
  - Rejection Analysis (any grouping, with a Pareto chart and the value lost)
  - Moulder Production (with the amount payable)
  - Order Position (PR 8; stock allocated to the earliest due orders)
  - Finishing Stock in Hand (PR 21)
  - Power Consumption (PR 27/28)
  - PM Plan vs Performed (PR 24)
- **Print format:** Load Test Certificate (PR 33).

## Roles

The app uses only standard ERPNext roles:

- System Manager
- Manufacturing Manager / User
- Quality Manager
- Maintenance Manager / User
- Stock Manager / User

## Open points for the client

These are marked `[ASSUMED]` in the design document:

1. Metal grade limits
2. Which sand specification is current (PR 46 or PR 32)
3. Moulder billing basis and rates
4. The melting loss %
5. The return-metal valuation rate
