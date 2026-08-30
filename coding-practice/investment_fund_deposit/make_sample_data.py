"""Generate synthetic train.csv / test.csv that mimic the quirks of the real
Predict-Investment-Fund-Deposit files, so the notebook can be smoke-tested
without the actual competition data. NOT part of the deliverable.
"""
import numpy as np, pandas as pd

rng = np.random.default_rng(0)
N_TRAIN, N_TEST = 5000, 2000
N = N_TRAIN + N_TEST

ONES = ['zero','one','two','three','four','five','six','seven','eight','nine']
TENS = {2: 'twenty', 3: 'thirty', 4: 'forty', 5: 'fifty', 6: 'sixty', 7: 'seventy',
        8: 'eighty', 9: 'ninety'}
TEENS = ['ten','eleven','twelve','thirteen','fourteen','fifteen','sixteen',
         'seventeen','eighteen','nineteen']


def to_words(n):
    if n < 10:
        return ONES[n]
    if n < 20:
        return TEENS[n - 10]
    t, o = divmod(n, 10)
    return TENS[t] if o == 0 else f'{TENS[t]}-{ONES[o]}'


age = rng.integers(18, 90, N)
job = rng.choice(['white-collar', 'blue-collar', 'retired', 'student', 'unemployed'],
                 N, p=[.45, .3, .12, .08, .05])
marital = rng.choice(['married', 'single', 'divorced'], N, p=[.6, .28, .12]).astype(object)
edu = rng.choice(['high school', 'college', 'primary'], N, p=[.5, .35, .15])
balance = (rng.gamma(2, 900, N) - 400).astype(int)
contacted = rng.random(N) < 0.35
days = np.where(contacted, rng.integers(1, 800, N).astype(float), np.nan)
n_contacts = np.where(contacted, rng.integers(1, 12, N), 0)
loan = rng.choice(['yes', 'no'], N, p=[.35, .65])
dur = rng.gamma(2.2, 130, N).astype(int) + 5   # seconds

# Target driven mostly by call duration (as in the real bank-marketing data).
logit = (-3.4 + 0.0060 * dur + 0.35 * (job == 'retired') + 0.30 * (edu == 'college')
         - 0.45 * (loan == 'yes') + 0.00004 * balance + 0.25 * contacted)
target = (rng.random(N) < 1 / (1 + np.exp(-logit))).astype(int)

# --- inject the messiness seen in the screenshots ---
age_str = np.array([str(a) for a in age], dtype=object)
word_mask = rng.random(N) < 0.15                      # ~15% spelled out
age_str[word_mask] = [to_words(a) for a in age[word_mask]]

marital[rng.random(N) < 0.06] = np.nan                # missing marital status
days_str = np.where(np.isnan(days), 'no contact',
                    pd.Series(days).round(1).astype(str)).astype(object)
days_str[rng.random(N) < 0.03] = np.nan               # genuine NaNs too

dur_str = [f'{d // 60} min {d % 60} sec' for d in dur]

df = pd.DataFrame({
    'id': np.arange(N), 'age': age_str, 'job_category': job,
    'marital_status': marital, 'education': edu, 'balance': balance,
    'days_since_last_call': days_str, 'no_of_contacts': n_contacts,
    'has_loan': loan, 'last_call_duration': dur_str, 'target': target,
})

df.iloc[:N_TRAIN].to_csv('train.csv', index=False)
df.iloc[N_TRAIN:].drop(columns='target').to_csv('test.csv', index=False)
df.iloc[N_TRAIN:][['id']].assign(pred_proba=0.5).to_csv('sample_submission.csv', index=False)
print('wrote train.csv / test.csv / sample_submission.csv')
print(df.head())
