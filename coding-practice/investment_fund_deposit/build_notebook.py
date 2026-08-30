"""Build the solution notebook laid out to match the provided Questions.ipynb:
the pre-existing cells are kept verbatim and each empty cell is filled in place.
"""
import json

md = lambda s: {"cell_type": "markdown", "metadata": {}, "source": s.strip().split('\n')}
code = lambda s: {"cell_type": "code", "execution_count": None, "metadata": {},
                  "outputs": [], "source": s.strip('\n').rstrip().split('\n')}

cells = []

# ===================== GIVEN =====================
cells.append(md("# Predict Investment Fund Deposit"))

cells.append(code("""
# If additional packages are needed but are not installed by default, uncomment the last two lines of this cell
# and replace <package list> with a list of additional packages.
# This will ensure the notebook has all the dependencies and works everywhere

#import sys
#!{sys.executable} -m pip install <package list>
"""))

# ---- GIVEN "# Libraries" cell, extended with what the solution needs ----
cells.append(code("""
# Libraries
import pandas as pd
import numpy as np
import sklearn

pd.set_option("display.max_columns", 101)
pd.set_option('display.max_colwidth', 100)

# --- added for this solution ---
import re
import warnings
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
plt.rcParams.update({'figure.dpi': 110, 'axes.grid': True, 'grid.alpha': 0.3})
RANDOM_STATE = 42
"""))

cells.append(md("""
## Data Description

| Column | Description |
|---|---|
| `id` | Unique ID corresponding to the customer |
| `age` | Age of the customer |
| `job_category` | Job Category of customer |
| `marital_status` | Marital Status of the customer |
| `education` | Education level of the customer |
| `balance` | Average yearly balance in customer's account |
| `days_since_last_call` | Days since last call to customer |
| `no_of_contacts` | Number of previous calls to customer |
| `has_loan` | Whether the customer has a loan or not |
| `last_call_duration` | Duration of call when the customer was last contacted. |
| `target` | Customer made the deposit or not (0 - no, 1 - yes) |
"""))

cells.append(code("""
# The information dataset for the training set is already loaded below
data = pd.read_csv('train.csv')
data.head()
"""))

# ===================== A1 =====================
cells.append(md("""
### A1. Audit the raw columns

Before any modelling, check what the columns actually contain. The dtype table is the tell:
columns that should be numeric have been read as `object`, which means they hold non-numeric text.
"""))

cells.append(code("""
# What is each column, and how much of it is missing?
audit = pd.DataFrame({
    'dtype': data.dtypes.astype(str),
    'n_unique': data.nunique(),
    'n_missing': data.isna().sum(),
    'example': [data[c].dropna().iloc[0] if data[c].notna().any() else None
                for c in data.columns],
})
display(audit)

# For every object column, show the values that are NOT parseable as numbers.
# This is what would silently become NaN under a naive pd.to_numeric().
print('\\nValues that a naive numeric conversion would destroy:\\n')
for col in ['age', 'last_call_duration', 'days_since_last_call', 'has_loan', 'marital_status']:
    vals = data[col].astype(str)
    bad = vals[pd.to_numeric(vals, errors='coerce').isna()]
    print(f'{col:22} {len(bad):>5}/{len(vals)} unparseable   e.g. {list(pd.unique(bad))[:5]}')
"""))

# ===================== A2 =====================
cells.append(md("""
### A2. Parsing functions

Four columns need real parsing, and each needs a *different* fix:

| Column | Problem | Fix |
|---|---|---|
| `age` | Mixed encodings: `45` **and** `"thirty-five"` | Parse spelled-out numerals |
| `last_call_duration` | Free text: `"4 min 28 sec"` | Regex to total seconds |
| `days_since_last_call` | Sentinel `"no contact"` mixed with floats and real `NaN` | Numeric column **plus** a flag |
| `has_loan` | `"yes"` / `"no"` | Map to 1 / 0 |

Every parser returns `NaN` for anything it cannot understand rather than raising, so one
unexpected value in `test.csv` cannot break the run. The assertions at the bottom pin the
behaviour to the exact strings seen in the data.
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
    \"\"\"'no contact' -> NaN (captured by an explicit flag), '368.0' -> 368.0.\"\"\"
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


# Pin behaviour to the exact strings observed in the data.
assert parse_age('45') == 45 and parse_age('thirty-five') == 35
assert parse_age('forty-seven') == 47 and parse_age('sixty') == 60
assert np.isnan(parse_age('???')) and np.isnan(parse_age(None))
assert parse_duration('4 min 28 sec') == 268 and parse_duration('1 min 33 sec') == 93
assert parse_duration('7 min 52 sec') == 472 and parse_duration('45 sec') == 45
assert np.isnan(parse_days('no contact')) and parse_days('368.0') == 368.0
assert parse_yes_no('yes') == 1 and parse_yes_no('no') == 0
print('all parser assertions passed')
"""))

# ===================== A3 =====================
cells.append(md("""
### A3. Feature engineering

Beyond parsing, five constructed features encode structure the raw columns hide:

- **`log_call_seconds`** — call duration is heavily right-skewed; the log makes the
  relationship closer to monotone for the linear model.
- **`never_contacted`** — the important one. `"no contact"` is *not* a missing measurement,
  it means the customer has never been called. Median-imputing it would fabricate a contact
  history that does not exist. Flag it, and leave the numeric column genuinely `NaN`.
- **`negative_balance` / `zero_balance`** — an overdrawn account is qualitatively different
  from a small positive one; the sign carries signal the magnitude does not.
- **`log_abs_balance`** — magnitude on a sane scale, separated from the sign.
- **`contacts_per_100_days`** — contact *intensity*. Ten calls last month is a very different
  customer from ten calls spread over three years.
"""))

cells.append(code("""
CATEGORICAL = ['job_category', 'marital_status', 'education']


def build_features(df):
    \"\"\"Raw competition frame -> tidy feature frame. Used for train and test alike.\"\"\"
    out = pd.DataFrame(index=df.index)

    out['age'] = df['age'].map(parse_age)
    out['balance'] = pd.to_numeric(df['balance'], errors='coerce')
    out['no_of_contacts'] = pd.to_numeric(df['no_of_contacts'], errors='coerce')
    out['has_loan'] = df['has_loan'].map(parse_yes_no)

    # Call duration: the strongest single predictor in this family of datasets.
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


X_raw = build_features(data)
y = data['target'].astype(int).values

# Sanity check: nothing should be silently all-NaN, and every range must be plausible.
check = X_raw.describe().T[['mean', 'min', 'max']]
check['n_missing'] = X_raw.isna().sum()
check['pct_missing'] = (100 * X_raw.isna().mean()).round(1)
display(check)

print('The only column with heavy missingness is days_since_last_call, and that is by')
print('construction -- those are exactly the never-contacted customers, already captured')
print('by the never_contacted flag. The tree model handles the remaining NaN natively.')
"""))

# ===================== A4 =====================
cells.append(md("""
### A4. Exploratory analysis
"""))

cells.append(code("""
fig, axes = plt.subplots(1, 3, figsize=(14, 3.6))

data['target'].value_counts().sort_index().plot(
    kind='bar', ax=axes[0], color=['#4C78A8', '#F58518'], rot=0)
axes[0].set_title('Class balance'); axes[0].set_xlabel('target'); axes[0].set_ylabel('customers')

axes[1].hist(X_raw['age'].dropna(), bins=35, color='#4C78A8')
axes[1].set_title('Age'); axes[1].set_xlabel('years')

axes[2].hist(X_raw['call_seconds'].dropna(), bins=45, color='#4C78A8')
axes[2].set_title('Last call duration (right-skewed)'); axes[2].set_xlabel('seconds')

plt.tight_layout(); plt.show()

print('Positive class is the minority (%.1f%%). AUC is insensitive to class imbalance,'
      % (100 * y.mean()))
print('so no resampling is needed -- it would only distort the predicted probabilities.')
"""))

cells.append(code("""
# Deposit rate by call-duration decile: is the relationship monotone?
tmp = pd.DataFrame({'sec': X_raw['call_seconds'], 'target': y}).dropna()
tmp['decile'] = pd.qcut(tmp['sec'], 10, labels=False, duplicates='drop')
rates = tmp.groupby('decile').agg(rate=('target', 'mean'), median_sec=('sec', 'median'))

fig, ax = plt.subplots(figsize=(7, 3.6))
ax.plot(rates['median_sec'], rates['rate'], marker='o', color='#F58518')
ax.axhline(y.mean(), ls='--', c='grey', label='overall rate')
ax.set_xlabel('median call duration in decile (seconds)')
ax.set_ylabel('deposit rate')
ax.set_title('Longer calls convert far more often')
ax.legend(); plt.tight_layout(); plt.show()

# Deposit rate by category level, annotated with group sizes so small groups are not over-read.
fig, axes = plt.subplots(1, 3, figsize=(14, 3.6))
for ax, col in zip(axes, CATEGORICAL):
    g = pd.DataFrame({col: X_raw[col], 'target': y}).groupby(col)['target']
    stats = pd.DataFrame({'rate': g.mean(), 'n': g.size()}).sort_values('rate')
    stats['rate'].plot(kind='barh', ax=ax, color='#4C78A8')
    ax.axvline(y.mean(), ls='--', c='grey')
    ax.set_title(f'Deposit rate by {col}'); ax.set_xlabel('rate'); ax.set_ylabel('')
    for i, (_, row) in enumerate(stats.iterrows()):
        ax.text(row['rate'], i, f"  n={int(row['n'])}", va='center', fontsize=8)
plt.tight_layout(); plt.show()

# Does the never-contacted flag carry signal on its own?
flag = pd.DataFrame({'never_contacted': X_raw['never_contacted'], 'target': y})
print(flag.groupby('never_contacted')['target'].agg(['mean', 'size']).round(4).to_string())
print('\\n-> the two groups convert at different rates, which justifies the flag')
print('   instead of imputing a number into days_since_last_call.')
"""))

# ===================== GIVEN: Machine Learning =====================
cells.append(md("""
## Machine Learning

Build a machine learning model that can predict the probability of a customer making a deposit.

- The model's performance will be evaluated on the basis of AUC ROC.
"""))

# ===================== B1 =====================
cells.append(md("""
### B1. Encode the categoricals

The three categoricals are low-cardinality, so one-hot encoding is appropriate. `pd.get_dummies`
is used rather than `OneHotEncoder` purely for version portability (the `sparse` /
`sparse_output` keyword was renamed across scikit-learn releases). The test file is loaded here
too, so both matrices can be built from one shared column template — that guarantees train and
test have identical columns in identical order.
"""))

cells.append(code("""
test = pd.read_csv('test.csv')
X_test_raw = build_features(test)

# One shared column template so train and test can never drift apart.
FEATURE_COLUMNS = pd.get_dummies(pd.concat([X_raw, X_test_raw], ignore_index=True),
                                 columns=CATEGORICAL).columns

def encode(frame):
    return (pd.get_dummies(frame, columns=CATEGORICAL)
              .reindex(columns=FEATURE_COLUMNS, fill_value=0)
              .astype(float))

X = encode(X_raw)
X_test = encode(X_test_raw)

assert list(X.columns) == list(X_test.columns), 'train/test columns misaligned'
print('design matrix:', X.shape, '  test:', X_test.shape)
print('\\ncolumns:', list(X.columns))
"""))

# ===================== B2 =====================
cells.append(md("""
### B2. Model selection by cross-validation

Three candidates spanning linear, bagged and boosted, compared on identical folds.
Stratified because the positive class is a minority; shuffled with a fixed seed so every
model sees the same splits and the comparison is apples-to-apples.
"""))

cells.append(code("""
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

# Choose by CV score rather than by assumption, and report the margin honestly:
# if the gap is smaller than the fold-to-fold spread, the winner is not really separated.
best_name = leaderboard.index[0]
gap = leaderboard['mean_auc'].iloc[0] - leaderboard['mean_auc'].iloc[1]
verdict = 'a real gap' if gap > leaderboard.loc[best_name, 'std_auc'] else 'within noise'
print(f'\\nSelected: {best_name}  (CV AUC {leaderboard.loc[best_name, "mean_auc"]:.4f})')
print(f'Margin over runner-up: {gap:.4f} vs fold std '
      f'{leaderboard.loc[best_name, "std_auc"]:.4f} -> {verdict}')

leaderboard
"""))

# ===================== B3 =====================
cells.append(md("""
### B3. Held-out performance
"""))

cells.append(code("""
X_fit, X_val, y_fit, y_val = train_test_split(
    X, y, test_size=0.25, stratify=y, random_state=RANDOM_STATE)

holdout_model = candidates[best_name]
holdout_model.fit(X_fit, y_fit)
val_proba = holdout_model.predict_proba(X_val)[:, 1]
val_auc = roc_auc_score(y_val, val_proba)
print(f'Hold-out AUC: {val_auc:.4f}')

fpr, tpr, _ = roc_curve(y_val, val_proba)
fig, ax = plt.subplots(figsize=(5, 4.4))
ax.plot(fpr, tpr, color='#F58518', lw=2, label=f'{best_name} (AUC = {val_auc:.4f})')
ax.plot([0, 1], [0, 1], ls='--', c='grey', label='random (AUC = 0.5)')
ax.set_xlabel('false positive rate'); ax.set_ylabel('true positive rate')
ax.set_title('ROC curve, held-out 25%'); ax.legend(loc='lower right')
plt.tight_layout(); plt.show()
"""))

# ===================== B4 =====================
cells.append(md("""
### B4. Top features

Permutation importance rather than a tree's built-in split counts: it measures the *actual
drop in AUC* when a column is shuffled, so it is comparable across model types and is not
biased toward high-cardinality features. Computed on the held-out split, never on the data
the model was fitted to.
"""))

cells.append(code("""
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
plt.tight_layout(); plt.show()

display(importance.head(10).round(4))
"""))

cells.append(md("""
**Caveat worth stating explicitly.** Call duration dominates the model, but it is only knowable
*after* the call has happened. A model leaning on it cannot decide *whom to call next*, because
at decision time the duration is still zero.

For the stated objective here — maximise ROC AUC on the provided test set — it belongs in the
model and is kept. If the business goal were prospective call-list targeting, this feature would
have to be dropped and the honest AUC would be materially lower. Those are two different
questions with two different right answers, and it is worth being explicit about which one is
being answered.
"""))

# ===================== GIVEN: Task =====================
cells.append(md("""
## Task:

- Submit the predictions on the test dataset using your optimized model
  Submit a CSV file with a header row plus each of the test entries, each on its own line.

The file (`submissions.csv`) should have exactly 2 columns:

| Column | Description |
|---|---|
| `id` | Unique ID corresponding to the customer |
| `pred_proba` | Predicted probability for class 1 |
"""))

cells.append(code("""
test = pd.read_csv('test.csv')
test.head()
"""))

# ===================== C1 =====================
cells.append(md("""
### C1. Refit on all training data and build the submission

Cross-validation has already estimated performance, so the final model is refit on 100% of
`train.csv` — holding data back now would only waste signal.
"""))

cells.append(code("""
final_model = candidates[best_name]
final_model.fit(X, y)

pred_proba = final_model.predict_proba(X_test)[:, 1]
submission_df = pd.DataFrame({'id': test['id'].values, 'pred_proba': pred_proba})

# Validate against the stated spec before writing anything.
assert list(submission_df.columns) == ['id', 'pred_proba']
assert len(submission_df) == len(test), f'{len(submission_df)} rows, expected {len(test)}'
assert submission_df['id'].is_unique, 'duplicate ids'
assert set(submission_df['id']) == set(test['id']), 'id set does not match test.csv'
assert submission_df['pred_proba'].notna().all(), 'NaN probabilities'
assert submission_df['pred_proba'].between(0, 1).all(), 'probabilities outside [0, 1]'

print(f'submission_df ready: {submission_df.shape}, model = {best_name}')
print(f'  proba range   : {submission_df["pred_proba"].min():.4f} - '
      f'{submission_df["pred_proba"].max():.4f}')
print(f'  mean predicted: {submission_df["pred_proba"].mean():.4f}  '
      f'(train rate {y.mean():.4f})')
submission_df.head()
"""))

# ===================== GIVEN =====================
cells.append(code("""
#Submission
submission_df.to_csv('submissions.csv', index=False)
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

n_code = sum(c['cell_type'] == 'code' for c in cells)
print(f'wrote notebook: {len(cells)} cells ({n_code} code, {len(cells)-n_code} markdown)')
