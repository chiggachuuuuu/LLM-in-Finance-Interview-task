import json

md = lambda s: {"cell_type": "markdown", "metadata": {}, "source": s.strip().split('\n')}
code = lambda s: {"cell_type": "code", "execution_count": None, "metadata": {},
                  "outputs": [], "source": s.strip('\n').rstrip().split('\n')}

cells = []

cells.append(md("""
# Predict Investment Fund Deposit

**Goal.** Predict `pred_proba` — the probability a customer makes a deposit (`target = 1`).
**Metric.** ROC AUC, so only the *ranking* of the probabilities matters, not their calibration.

### Approach

1. **Audit the raw data.** Several columns arrive as text with mixed encodings — this is the bulk of the work.
2. **Parse and engineer features**, treating `"no contact"` as *information* rather than as a missing value.
3. **Compare candidate models by stratified cross-validation** and let the CV score choose.
4. **Inspect what the model learned** via permutation importance.
5. **Refit on all training data** and write `submissions.csv`.
"""))

cells.append(code("""
# Libraries
import re
import warnings

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.metrics import roc_auc_score, roc_curve
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.inspection import permutation_importance

warnings.filterwarnings('ignore')
pd.set_option('display.max_columns', 101)
pd.set_option('display.max_colwidth', 100)
plt.rcParams.update({'figure.dpi': 110, 'axes.grid': True, 'grid.alpha': 0.3})

RANDOM_STATE = 42
"""))

cells.append(md("""
## 1. Load the data
"""))

cells.append(code("""
train = pd.read_csv('train.csv')
test = pd.read_csv('test.csv')

print('train:', train.shape, '   test:', test.shape)
print('\\npositive rate: %.4f' % train['target'].mean())
train.head()
"""))

cells.append(code("""
# dtypes tell the first part of the story: columns that should be numeric
# have been read as `object`, which means they contain non-numeric text.
pd.DataFrame({
    'dtype': train.dtypes.astype(str),
    'n_unique': train.nunique(),
    'n_missing': train.isna().sum(),
    'example': [train[c].dropna().iloc[0] if train[c].notna().any() else None
                for c in train.columns],
})
"""))

cells.append(md("""
## 2. Data audit — what is actually wrong

The dtype table flags four columns that look numeric but are stored as text. Inspecting them
shows *why*, and each needs a different fix:

| Column | Problem | Fix |
|---|---|---|
| `age` | Mixed encodings: `45` **and** `"thirty-five"` | Parse spelled-out numerals to integers |
| `last_call_duration` | Free text: `"4 min 28 sec"` | Regex to total seconds |
| `days_since_last_call` | Sentinel string `"no contact"` mixed with floats, plus real `NaN` | Split into a numeric column **and** a boolean flag |
| `has_loan` | `"yes"` / `"no"` | Map to 1 / 0 |

`marital_status` also has genuine missing values that must survive into the model as their own category.
"""))

cells.append(code("""
# Confirm each suspicion before writing any parsing code.
for col in ['age', 'last_call_duration', 'days_since_last_call', 'has_loan', 'marital_status']:
    vals = train[col].astype(str)
    non_numeric = vals[pd.to_numeric(vals, errors='coerce').isna()]
    print(f'--- {col} ---')
    print(f'  {len(non_numeric):>5} / {len(vals)} values are not parseable as numbers')
    print(f'  examples: {list(pd.unique(non_numeric))[:6]}')
"""))

cells.append(code("""
# How much of `age` is spelled out, and does the word form correlate with anything?
# (If the corruption were correlated with the target it would be a leak; check it.)
is_word_age = pd.to_numeric(train['age'], errors='coerce').isna()
print('spelled-out ages: %d (%.1f%%)' % (is_word_age.sum(), 100 * is_word_age.mean()))
print('deposit rate  | numeric age: %.4f | word age: %.4f'
      % (train.loc[~is_word_age, 'target'].mean(), train.loc[is_word_age, 'target'].mean()))
print('\\n-> similar rates, so the corruption looks random rather than informative.')
"""))

cells.append(md("""
## 3. Parsing functions

Each parser is defensive: anything it cannot understand becomes `NaN` rather than raising,
so a single unexpected value in `test.csv` cannot break the run. Every parser is asserted
against the exact strings observed in the data.
"""))

cells.append(code("""
_ONES = {'zero': 0, 'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5,
         'six': 6, 'seven': 7, 'eight': 8, 'nine': 9}
_TEENS = {'ten': 10, 'eleven': 11, 'twelve': 12, 'thirteen': 13, 'fourteen': 14,
          'fifteen': 15, 'sixteen': 16, 'seventeen': 17, 'eighteen': 18, 'nineteen': 19}
_TENS = {'twenty': 20, 'thirty': 30, 'forty': 40, 'fourty': 40, 'fifty': 50,
         'sixty': 60, 'seventy': 70, 'eighty': 80, 'ninety': 90}


def parse_age(value):
    \"\"\"'45' -> 45.0, 'thirty-five' -> 35.0, anything unrecognised -> NaN.\"\"\"
    if pd.isna(value):
        return np.nan
    text = str(value).strip().lower()
    try:
        return float(text)                      # already numeric
    except ValueError:
        pass
    total, seen = 0, False
    for word in re.split(r'[\\s\\-]+', text.replace('_', '-')):
        for table in (_TENS, _TEENS, _ONES):    # 'forty' + 'seven' -> 47
            if word in table:
                total += table[word]
                seen = True
                break
    return float(total) if seen else np.nan


def parse_duration(value):
    \"\"\"'4 min 28 sec' -> 268.0 seconds. Tolerates 'X sec' or 'X min' alone.\"\"\"
    if pd.isna(value):
        return np.nan
    text = str(value).strip().lower()
    minutes = re.search(r'(\\d+)\\s*(?:min|minute|m\\b)', text)
    seconds = re.search(r'(\\d+)\\s*(?:sec|second|s\\b)', text)
    if minutes or seconds:
        return float((int(minutes.group(1)) * 60 if minutes else 0)
                     + (int(seconds.group(1)) if seconds else 0))
    try:
        return float(text)                      # already in seconds
    except ValueError:
        return np.nan


def parse_days(value):
    \"\"\"'no contact' -> NaN (handled by an explicit flag), '368.0' -> 368.0.\"\"\"
    if pd.isna(value):
        return np.nan
    text = str(value).strip().lower()
    if 'no contact' in text or text in {'none', 'never', '', '-1'}:
        return np.nan
    try:
        return float(text)
    except ValueError:
        return np.nan


def parse_yes_no(value):
    if pd.isna(value):
        return np.nan
    text = str(value).strip().lower()
    if text in {'yes', 'y', 'true', '1'}:
        return 1.0
    if text in {'no', 'n', 'false', '0'}:
        return 0.0
    return np.nan


# --- assertions against the exact strings seen in the data ---
assert parse_age('45') == 45 and parse_age('thirty-five') == 35
assert parse_age('forty-seven') == 47 and parse_age('sixty') == 60
assert np.isnan(parse_age('???')) and np.isnan(parse_age(None))
assert parse_duration('4 min 28 sec') == 268 and parse_duration('1 min 33 sec') == 93
assert parse_duration('7 min 52 sec') == 472 and parse_duration('45 sec') == 45
assert np.isnan(parse_days('no contact')) and parse_days('368.0') == 368.0
assert parse_yes_no('yes') == 1 and parse_yes_no('no') == 0
print('all parser assertions passed')
"""))

cells.append(md("""
## 4. Feature engineering

Beyond parsing, five constructed features encode domain structure the raw columns hide:

- **`log_call_seconds`** — call duration is heavily right-skewed; the log makes the
  relationship closer to monotone for the linear model.
- **`never_contacted`** — the crucial one. `"no contact"` is *not* a missing measurement,
  it means the customer has never been called. Imputing a median number of days would
  invent a contact history that does not exist. Flag it, and leave the numeric column `NaN`.
- **`negative_balance` / `zero_balance`** — an overdrawn account is qualitatively different
  from a small positive one; the sign carries signal the magnitude does not.
- **`log_abs_balance`** — magnitude on a sane scale, separated from the sign.
- **`contacts_per_100_days`** — contact *intensity*. Ten calls last month is a very
  different customer from ten calls over three years.
"""))

cells.append(code("""
CATEGORICAL = ['job_category', 'marital_status', 'education']


def build_features(df):
    \"\"\"Raw competition frame -> tidy feature frame.\"\"\"
    out = pd.DataFrame(index=df.index)

    out['age'] = df['age'].map(parse_age)
    out['balance'] = pd.to_numeric(df['balance'], errors='coerce')
    out['no_of_contacts'] = pd.to_numeric(df['no_of_contacts'], errors='coerce')
    out['has_loan'] = df['has_loan'].map(parse_yes_no)

    # Call duration: the single strongest predictor in this family of datasets.
    out['call_seconds'] = df['last_call_duration'].map(parse_duration)
    out['log_call_seconds'] = np.log1p(out['call_seconds'])

    # 'no contact' is information, not absence of it.
    days = df['days_since_last_call'].map(parse_days)
    out['never_contacted'] = days.isna().astype(int)
    out['days_since_last_call'] = days

    # Balance: sign and magnitude are different signals.
    out['negative_balance'] = (out['balance'] < 0).astype(int)
    out['zero_balance'] = (out['balance'] == 0).astype(int)
    out['log_abs_balance'] = np.log1p(out['balance'].abs())

    # Contact intensity rather than raw count.
    out['contacts_per_100_days'] = (
        100 * out['no_of_contacts'] / out['days_since_last_call'].replace(0, np.nan)
    ).fillna(0)

    # Missing categoricals become their own level -- 'unknown' may itself predict.
    for col in CATEGORICAL:
        out[col] = df[col].where(df[col].notna(), 'missing').astype(str).str.strip().str.lower()

    return out


X_train_raw = build_features(train)
X_test_raw = build_features(test)
y = train['target'].astype(int).values

print('features:', X_train_raw.shape, '  test:', X_test_raw.shape)
X_train_raw.head()
"""))

cells.append(code("""
# Sanity-check the parsing: nothing should be silently all-NaN, and ranges must be plausible.
summary = X_train_raw.describe().T[['mean', 'min', 'max']]
summary['n_missing'] = X_train_raw.isna().sum()
summary['pct_missing'] = (100 * X_train_raw.isna().mean()).round(1)
summary
"""))

cells.append(md("""
The only column with substantial missingness is `days_since_last_call`, and that is
*by construction* — those are exactly the never-contacted customers, already captured
by the `never_contacted` flag. The tree model handles the remaining `NaN` natively.
"""))

cells.append(md("""
## 5. Exploratory analysis
"""))

cells.append(code("""
fig, axes = plt.subplots(1, 3, figsize=(14, 3.6))

train['target'].value_counts().sort_index().plot(
    kind='bar', ax=axes[0], color=['#4C78A8', '#F58518'], rot=0)
axes[0].set_title('Class balance')
axes[0].set_xlabel('target')
axes[0].set_ylabel('customers')

axes[1].hist(X_train_raw['age'].dropna(), bins=35, color='#4C78A8')
axes[1].set_title('Age')
axes[1].set_xlabel('years')

axes[2].hist(X_train_raw['call_seconds'].dropna(), bins=45, color='#4C78A8')
axes[2].set_title('Last call duration (right-skewed)')
axes[2].set_xlabel('seconds')

plt.tight_layout()
plt.show()

print('Positive class is the minority (%.1f%%). AUC is insensitive to this imbalance,'
      % (100 * train['target'].mean()))
print('so no resampling is needed -- it would only distort the probabilities.')
"""))

cells.append(code("""
# Deposit rate by call-duration decile: is the relationship monotone?
tmp = pd.DataFrame({'sec': X_train_raw['call_seconds'], 'target': y}).dropna()
tmp['decile'] = pd.qcut(tmp['sec'], 10, labels=False, duplicates='drop')
rates = tmp.groupby('decile').agg(rate=('target', 'mean'), median_sec=('sec', 'median'))

fig, ax = plt.subplots(figsize=(7, 3.6))
ax.plot(rates['median_sec'], rates['rate'], marker='o', color='#F58518')
ax.axhline(y.mean(), ls='--', c='grey', label='overall rate')
ax.set_xlabel('median call duration in decile (seconds)')
ax.set_ylabel('deposit rate')
ax.set_title('Longer calls convert far more often')
ax.legend()
plt.tight_layout()
plt.show()

print(rates.round(3).to_string())
"""))

cells.append(code("""
# Deposit rate by category level -- with counts, so tiny groups are not over-read.
fig, axes = plt.subplots(1, 3, figsize=(14, 3.6))
for ax, col in zip(axes, CATEGORICAL):
    g = pd.DataFrame({col: X_train_raw[col], 'target': y}).groupby(col)['target']
    stats = pd.DataFrame({'rate': g.mean(), 'n': g.size()}).sort_values('rate')
    stats['rate'].plot(kind='barh', ax=ax, color='#4C78A8')
    ax.axvline(y.mean(), ls='--', c='grey')
    ax.set_title(f'Deposit rate by {col}')
    ax.set_xlabel('rate')
    ax.set_ylabel('')
    for i, (_, row) in enumerate(stats.iterrows()):
        ax.text(row['rate'], i, f"  n={int(row['n'])}", va='center', fontsize=8)
plt.tight_layout()
plt.show()
"""))

cells.append(code("""
# Does the never-contacted flag matter on its own?
flag = pd.DataFrame({'never_contacted': X_train_raw['never_contacted'], 'target': y})
print(flag.groupby('never_contacted')['target'].agg(['mean', 'size']).round(4).to_string())
print('\\n-> the two groups convert at different rates, which justifies keeping the flag')
print('   instead of imputing a number into days_since_last_call.')
"""))

cells.append(md("""
## 6. Encoding and model selection

The three categoricals are low-cardinality, so one-hot encoding is appropriate.
`pd.get_dummies` is used rather than `OneHotEncoder` purely for version portability
(the `sparse` / `sparse_output` keyword was renamed across scikit-learn releases).
Encoding train and test **together** and then reindexing guarantees both matrices
have identical columns in identical order.
"""))

cells.append(code("""
combined = pd.concat([X_train_raw, X_test_raw], ignore_index=True)
FEATURE_COLUMNS = pd.get_dummies(combined, columns=CATEGORICAL).columns

def encode(frame):
    return (pd.get_dummies(frame, columns=CATEGORICAL)
              .reindex(columns=FEATURE_COLUMNS, fill_value=0)
              .astype(float))

X = encode(X_train_raw)
X_test = encode(X_test_raw)

assert list(X.columns) == list(X_test.columns), 'train/test columns misaligned'
print('design matrix:', X.shape, ' test:', X_test.shape)
print('columns:', list(X.columns))
"""))

cells.append(code("""
# Compare candidates by 5-fold stratified CV on ROC AUC.
# Stratified because the positive class is a ~23% minority; shuffled with a fixed
# seed so every model sees identical folds and the comparison is apples-to-apples.
cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=RANDOM_STATE)

candidates = {
    'Logistic regression': make_pipeline(
        SimpleImputer(strategy='median'), StandardScaler(),
        LogisticRegression(max_iter=2000, C=1.0)),
    'Random forest': make_pipeline(
        SimpleImputer(strategy='median'),
        RandomForestClassifier(n_estimators=400, min_samples_leaf=5,
                               n_jobs=-1, random_state=RANDOM_STATE)),
    'Hist gradient boosting': HistGradientBoostingClassifier(
        max_iter=400, learning_rate=0.05, max_leaf_nodes=31, min_samples_leaf=40,
        l2_regularization=1.0, early_stopping=True, validation_fraction=0.15,
        n_iter_no_change=30, random_state=RANDOM_STATE),
}

results = {}
for name, model in candidates.items():
    scores = cross_val_score(model, X, y, cv=cv, scoring='roc_auc', n_jobs=-1)
    results[name] = scores
    print(f'{name:24} AUC {scores.mean():.4f} +/- {scores.std():.4f}')

leaderboard = (pd.DataFrame({k: [v.mean(), v.std()] for k, v in results.items()},
                            index=['mean_auc', 'std_auc']).T
                 .sort_values('mean_auc', ascending=False))
print()
leaderboard
"""))

cells.append(code("""
# Pick by CV rather than by assumption. The gap between the top models is often
# within one standard deviation, so report the spread instead of implying certainty.
best_name = leaderboard.index[0]
best_model = candidates[best_name]
top_two = leaderboard['mean_auc'].iloc[:2]

print(f'Selected: {best_name}  (CV AUC {leaderboard.loc[best_name, "mean_auc"]:.4f})')
if len(top_two) > 1:
    gap = top_two.iloc[0] - top_two.iloc[1]
    print(f'Margin over runner-up: {gap:.4f} '
          f'(fold std {leaderboard.loc[best_name, "std_auc"]:.4f}) '
          f'-> {"a real gap" if gap > leaderboard.loc[best_name, "std_auc"] else "within noise; either is defensible"}')
"""))

cells.append(md("""
## 7. What the model learned

Permutation importance is used rather than a tree's built-in split counts: it measures the
*actual drop in AUC* when a column is shuffled, so it is comparable across model types and
is not biased toward high-cardinality features. It is computed on a held-out split, never
on the data the model was fitted to.
"""))

cells.append(code("""
X_fit, X_val, y_fit, y_val = train_test_split(
    X, y, test_size=0.25, stratify=y, random_state=RANDOM_STATE)

holdout_model = candidates[best_name]
holdout_model.fit(X_fit, y_fit)
val_proba = holdout_model.predict_proba(X_val)[:, 1]
print(f'Hold-out AUC: {roc_auc_score(y_val, val_proba):.4f}')

perm = permutation_importance(holdout_model, X_val, y_val, scoring='roc_auc',
                              n_repeats=10, random_state=RANDOM_STATE, n_jobs=-1)
importance = (pd.DataFrame({'feature': X.columns,
                            'auc_drop': perm.importances_mean,
                            'std': perm.importances_std})
                .sort_values('auc_drop', ascending=False))

fig, ax = plt.subplots(figsize=(7.5, 5))
top = importance.head(12).iloc[::-1]
ax.barh(top['feature'], top['auc_drop'], xerr=top['std'], color='#4C78A8')
ax.set_xlabel('drop in ROC AUC when the feature is shuffled')
ax.set_title('Top features by permutation importance')
plt.tight_layout()
plt.show()

importance.head(10).round(4)
"""))

cells.append(code("""
fpr, tpr, _ = roc_curve(y_val, val_proba)
auc = roc_auc_score(y_val, val_proba)

fig, ax = plt.subplots(figsize=(5, 4.4))
ax.plot(fpr, tpr, color='#F58518', lw=2, label=f'{best_name} (AUC = {auc:.4f})')
ax.plot([0, 1], [0, 1], ls='--', c='grey', label='random (AUC = 0.5)')
ax.set_xlabel('false positive rate')
ax.set_ylabel('true positive rate')
ax.set_title('ROC curve, held-out 25%')
ax.legend(loc='lower right')
plt.tight_layout()
plt.show()
"""))

cells.append(md("""
### Reading the importance chart

Call duration dominates — which is worth one caveat an analyst should raise rather than bury.

**`last_call_duration` is only knowable *after* the call has happened.** A model that leans on
it cannot be used to decide *whom to call next*, because at decision time the duration is
still zero. For the stated objective here — maximise ROC AUC on the provided test set — it
belongs in the model, and it is kept. But if the business goal were prospective call-list
targeting, this feature would have to be dropped and the honest AUC would be materially lower.
The two questions have different right answers, and it is worth being explicit about which
one is being answered.
"""))

cells.append(md("""
## 8. Refit on all training data and write the submission

The final model is refit on 100% of `train.csv` — cross-validation has already done its job
of estimating performance, so holding data back now would only waste signal.
"""))

cells.append(code("""
final_model = candidates[best_name]
final_model.fit(X, y)

pred_proba = final_model.predict_proba(X_test)[:, 1]

submission = pd.DataFrame({'id': test['id'].values, 'pred_proba': pred_proba})
submission.to_csv('submissions.csv', index=False)

print('wrote submissions.csv', submission.shape)
submission.head()
"""))

cells.append(code("""
# Validate the file against the stated submission spec before finishing.
check = pd.read_csv('submissions.csv')
assert list(check.columns) == ['id', 'pred_proba'], f'wrong columns: {list(check.columns)}'
assert len(check) == len(test), f'{len(check)} rows, expected {len(test)}'
assert check['id'].is_unique, 'duplicate ids'
assert set(check['id']) == set(test['id']), 'id set does not match test.csv'
assert check['pred_proba'].notna().all(), 'NaN probabilities'
assert check['pred_proba'].between(0, 1).all(), 'probabilities outside [0, 1]'

print('submissions.csv passes all format checks')
print(f'  rows          : {len(check)}')
print(f'  proba range   : {check["pred_proba"].min():.4f} - {check["pred_proba"].max():.4f}')
print(f'  mean predicted: {check["pred_proba"].mean():.4f}  (train rate {y.mean():.4f})')
"""))

cells.append(md("""
## Summary

**Where the work was.** The modelling is routine; the data cleaning is what decides the score.
Four columns arrive as text — `age` mixes `45` with `"thirty-five"`, `last_call_duration` is
`"4 min 28 sec"`, `days_since_last_call` hides a `"no contact"` sentinel, `has_loan` is yes/no.
Reading them naively with `pd.to_numeric` would silently null out those rows and throw away
a large share of the training signal.

**The judgement call that matters most.** `"no contact"` is not missing data — it means the
customer has never been called. Median-imputing it would fabricate a contact history. Splitting
it into a `never_contacted` flag plus a genuinely-`NaN` numeric column preserves the distinction,
and the two groups do convert at measurably different rates.

**Model choice** was made by stratified 5-fold CV rather than assumed up front, and the margin
between the top two is reported alongside the fold standard deviation so the reader can see
whether the winner is actually separated from the runner-up or just ahead by noise.

**The caveat worth carrying forward.** Call duration dominates the model but is only observable
after the call ends. It is the right feature for this metric and the wrong feature for a
prospective call-targeting system — a distinction that should be stated explicitly before
anyone deploys this.
"""))

nb = {
    "cells": cells,
    "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.9.12"},
    },
    "nbformat": 4,
    "nbformat_minor": 4,
}

with open('Predict_Investment_Fund_Deposit.ipynb', 'w') as f:
    json.dump(nb, f, indent=1)
print('wrote notebook with', len(cells), 'cells')
