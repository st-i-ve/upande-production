# Margin Par naming: "Value Adders" stays

On Mutara (`main`) Value Adders were renamed to Casual Labourers (commit 1d41785 and follow-ups).
The `marginpar` branch keeps **Value Adders**: doctype `Value Adder Work`, designation `Value Adder`,
route `value-adders`, UI labels, and the mobile/API names (`productionListValueAdders`,
`list_value_adders`, `value_adder_summary`, `value_adder_detail`).

`marginpar` has no `rename_value_adder_to_casual_labour` patch and no `RENAMED_API_PATHS` map.
The guarded pre_model_sync patch `keep_value_adder_naming` renames a site back if it ever ran the Mutara
rename (a no-op elsewhere).

## When merging `mutara/main` into `marginpar`

Do not accept the rename. After `git merge`, check `grep -rniE "casual.?labour" frontend/src upande_production --include=*.py --include=*.ts --include=*.tsx --include=*.json`.
On conflict or silent re-application in these places, keep the marginpar (Value Adder) side:

- doctype folder `production/doctype/value_adder_work/` (no `casual_labour_work/`), Links to "Value Adder Work"
- `frontend/src/pages/ValueAdders.tsx`, `components/valueadders/`, route/nav `value-adders`, `lib/api.ts`, `router.ts`
- `api/production.py`, `api/overview.py`, `mobile/api.py` function names, and the `MOBILE_ENDPOINTS` names in `hooks.py`
- `patches.txt`: drop `rename_value_adder_to_casual_labour`; `hooks.py`: drop `RENAMED_API_PATHS` and its `.update`
- `fixtures/custom_html_block.json` nav entry `['value-adders', 'Value Adders', ...]`
- Keep every non-naming change from main (logic, tests, other features), then rebuild `frontend` (`npm run build`) and commit `public/dist`.
