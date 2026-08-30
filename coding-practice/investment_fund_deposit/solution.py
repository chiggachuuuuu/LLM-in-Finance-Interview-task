"""Core cleaning + modelling logic for Predict Investment Fund Deposit.

Kept as a module so the notebook's logic can be unit-tested. The notebook
carries the same code inline (it must be self-contained for submission).
"""
import re
import numpy as np
import pandas as pd

# ---------------------------------------------------------------- parsing ---

_ONES = {'zero': 0, 'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5,
         'six': 6, 'seven': 7, 'eight': 8, 'nine': 9}
_TEENS = {'ten': 10, 'eleven': 11, 'twelve': 12, 'thirteen': 13, 'fourteen': 14,
          'fifteen': 15, 'sixteen': 16, 'seventeen': 17, 'eighteen': 18,
          'nineteen': 19}
_TENS = {'twenty': 20, 'thirty': 30, 'forty': 40, 'fourty': 40, 'fifty': 50,
         'sixty': 60, 'seventy': 70, 'eighty': 80, 'ninety': 90}


def parse_age(value):
    """'45' -> 45.0, 'thirty-five' -> 35.0, junk/missing -> NaN."""
    if pd.isna(value):
        return np.nan
    text = str(value).strip().lower()
    try:                                    # already numeric
        return float(text)
    except ValueError:
        pass
    total, seen = 0, False
    for word in re.split(r'[\s\-]+', text.replace('_', '-')):
        if word in _TENS:
            total += _TENS[word]; seen = True
        elif word in _TEENS:
            total += _TEENS[word]; seen = True
        elif word in _ONES:
            total += _ONES[word]; seen = True
    return float(total) if seen else np.nan


def parse_duration(value):
    """'4 min 28 sec' -> 268.0 seconds. Also handles bare 'X sec' / 'X min'
    and a plain number (already seconds)."""
    if pd.isna(value):
        return np.nan
    text = str(value).strip().lower()
    minutes = re.search(r'(\d+)\s*(?:min|m\b|minute)', text)
    seconds = re.search(r'(\d+)\s*(?:sec|s\b|second)', text)
    if minutes or seconds:
        return float((int(minutes.group(1)) * 60 if minutes else 0)
                     + (int(seconds.group(1)) if seconds else 0))
    try:
        return float(text)
    except ValueError:
        return np.nan


def parse_days(value):
    """'no contact' -> NaN (never contacted), '368.0' -> 368.0."""
    if pd.isna(value):
        return np.nan
    text = str(value).strip().lower()
    if 'no contact' in text or text in {'none', 'never', '-1', ''}:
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


# ------------------------------------------------------------ engineering ---

NUMERIC = ['age', 'balance', 'no_of_contacts', 'has_loan', 'call_seconds',
           'log_call_seconds', 'days_since_last_call', 'never_contacted',
           'negative_balance', 'zero_balance', 'log_abs_balance',
           'contacts_per_100_days']
CATEGORICAL = ['job_category', 'marital_status', 'education']


def clean(df):
    """Raw competition frame -> tidy numeric/categorical feature frame."""
    out = pd.DataFrame(index=df.index)

    out['age'] = df['age'].map(parse_age)
    out['balance'] = pd.to_numeric(df['balance'], errors='coerce')
    out['no_of_contacts'] = pd.to_numeric(df['no_of_contacts'], errors='coerce')
    out['has_loan'] = df['has_loan'].map(parse_yes_no)

    # Call duration is the strongest single signal; keep a log version too
    # because the raw distribution is heavily right-skewed.
    out['call_seconds'] = df['last_call_duration'].map(parse_duration)
    out['log_call_seconds'] = np.log1p(out['call_seconds'])

    # 'no contact' is information, not absence of it -- flag it explicitly
    # rather than letting the imputer invent a number.
    days = df['days_since_last_call'].map(parse_days)
    out['never_contacted'] = days.isna().astype(int)
    out['days_since_last_call'] = days

    # Balance shape: sign and magnitude carry different signals.
    out['negative_balance'] = (out['balance'] < 0).astype(int)
    out['zero_balance'] = (out['balance'] == 0).astype(int)
    out['log_abs_balance'] = np.log1p(out['balance'].abs())

    # Contact intensity: many calls in a short window != many calls ever.
    out['contacts_per_100_days'] = (
        100 * out['no_of_contacts'] / out['days_since_last_call'].replace(0, np.nan)
    ).fillna(0)

    for col in CATEGORICAL:
        out[col] = df[col].astype('object').where(df[col].notna(), 'missing')
        out[col] = out[col].astype(str).str.strip().str.lower().astype('category')

    return out[NUMERIC + CATEGORICAL]


# --------------------------------------------------------------- modelling ---

def encode(X, template_columns=None):
    """One-hot the categoricals. get_dummies is used instead of sklearn's
    OneHotEncoder purely for version portability (the sparse/sparse_output
    keyword was renamed across sklearn releases). Aligning to
    `template_columns` guarantees train and test share an identical matrix.
    """
    D = pd.get_dummies(X, columns=CATEGORICAL, dummy_na=False)
    if template_columns is not None:
        D = D.reindex(columns=template_columns, fill_value=0)
    return D.astype(float)


def build_model(random_state=42):
    from sklearn.ensemble import HistGradientBoostingClassifier
    # Handles NaN natively (days_since_last_call is ~65% missing by design),
    # captures the non-linear duration effect, and needs no scaling.
    return HistGradientBoostingClassifier(
        max_iter=400, learning_rate=0.06, max_leaf_nodes=31,
        min_samples_leaf=40, l2_regularization=1.0,
        early_stopping=True, validation_fraction=0.15,
        n_iter_no_change=30, random_state=random_state,
    )
