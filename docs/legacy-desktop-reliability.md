# Legacy bench saves and tube reserve

**Save as** writes the editable scene. **Export** writes the matched scene and completed numerical report, omitting viewport rays and reusing the run. Both use the bench's UTF-8 temporary sibling and atomic replacement. Only a successful scene save changes the file association or marks the bench saved. Cancel or a failed replacement leaves the previous file and working session intact.

## Reading a tube result

The banner on both pages reports the **original** layout's limiting clearance and reserve margin. The bench, plot and candidate details show **nominal** geometry after reserve. Bench edits retain the original verdict. Requalify edited layouts in the tube solver, including when the original passed.

Open `{"design": {}, "layout": [[160, 6.8]]}`. Original clearance is +0.058018738389 mm before the required 0.15 mm reserve. The −0.091981261611 mm reserve margin fails even though nominal clearance is +0.056916028482 mm. **Tube reserve failed** records this shortfall without implying axis contact. A nominal violation can coexist with that warning.

At the same station, a 7.0 mm bore radius passes. A radius of 6.8919812616109 mm gives an inconclusive source check. Failed and unresolved rows cannot enter the frontier or be applied. Older rows with only a `clear` flag retain that flag's meaning. A failed lower bound alone stays unresolved.

## File compatibility

Current bench readers accept legacy `vaneplan.bench/1` and `vaneplan.bench/2` files. The legacy window still rejects profile baffles. The [fc54b75 reader](https://github.com/firozkhanphy/VanePlan/blob/fc54b75a40eaec2f3b41435237c6db6a1fc1f28e/bench.py) rejects files containing `tube_import` under **both** schema names. Keep the original tube file and use a current reader. Never remove `tube_import` to bypass this check. It preserves the fixed inputs for rechecking on load.

With the desktop extra installed, set `QT_QPA_PLATFORM=offscreen` and run `python -m unittest -v test_legacy_desktop_reliability test_m0_reliability`.
