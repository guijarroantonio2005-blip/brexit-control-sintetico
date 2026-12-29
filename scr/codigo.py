import pandas as pd
import numpy as np
from scipy.optimize import minimize
import matplotlib.pyplot as plt

datos = pd.read_csv("data/raw/oecd_gdp_components.csv")
poblacion = pd.read_csv("data/raw/oecd_population.csv")

# 1. PIB real y población -> PIB per cápita
pib_real = datos[
    (datos['Transaction'] == 'Gross domestic product') &
    (datos['PRICE_BASE'] == 'L')
][['Reference area', 'TIME_PERIOD', 'OBS_VALUE']]

pob = poblacion[['Reference area', 'TIME_PERIOD', 'OBS_VALUE']].sort_values(by='Reference area')

df_unido = pd.merge(pib_real, pob, on=['Reference area', 'TIME_PERIOD'], how='inner', suffixes=('_pib', '_pob'))
df_unido['pib_per_capita'] = df_unido['OBS_VALUE_pib'] / df_unido['OBS_VALUE_pob']

# Eliminamos países que no tengan los 100 trimestres
df_unido = df_unido.groupby('Reference area').filter(lambda x: len(x) == 100)

# PIB real per cápita en índice base 2016-Q2 = 100
base_2016_q2 = df_unido[df_unido['TIME_PERIOD'] == '2016-Q2'].set_index('Reference area')['pib_per_capita']
df_unido['indice_pib_pc'] = (
    df_unido['pib_per_capita'] / df_unido['Reference area'].map(base_2016_q2)
) * 100

# 2. Inversión (% del PIB)
inversion = datos[
    (datos['Transaction'] == 'Gross capital formation') &
    (datos['PRICE_BASE'] == 'L')
][['Reference area', 'TIME_PERIOD', 'OBS_VALUE']].rename(columns={'OBS_VALUE': 'inversion'})

df_unido = pd.merge(df_unido, inversion, on=['Reference area', 'TIME_PERIOD'], how='inner')
df_unido['inversion_pct_pib'] = (df_unido['inversion'] / df_unido['OBS_VALUE_pib']) * 100

# 3. Apertura comercial ((Importaciones + Exportaciones) / PIB) * 100
importacion = datos[
    (datos['Transaction'] == 'Imports of goods and services') &
    (datos['PRICE_BASE'] == 'L')
][['Reference area', 'TIME_PERIOD', 'OBS_VALUE']].rename(columns={'OBS_VALUE': 'importacion'})

exportacion = datos[
    (datos['Transaction'] == 'Exports of goods and services') &
    (datos['PRICE_BASE'] == 'L')
][['Reference area', 'TIME_PERIOD', 'OBS_VALUE']].rename(columns={'OBS_VALUE': 'exportacion'})

comercio = pd.merge(importacion, exportacion, on=['Reference area', 'TIME_PERIOD'], how='inner')
comercio = pd.merge(
    comercio,
    df_unido[['Reference area', 'TIME_PERIOD', 'OBS_VALUE_pib']],
    on=['Reference area', 'TIME_PERIOD'],
    how='inner'
)
comercio['apertura_comercial'] = (comercio['importacion'] + comercio['exportacion']) / comercio['OBS_VALUE_pib'] * 100

df_unido = pd.merge(
    comercio[['Reference area', 'TIME_PERIOD', 'importacion', 'exportacion', 'apertura_comercial']],
    df_unido,
    on=['Reference area', 'TIME_PERIOD'],
    how='inner'
)

# Eliminamos Chile por datos incompletos.

df_unido = df_unido[~df_unido['Reference area'].isin(['Chile'])]

# 4. Deflactor del PIB (base 2016-Q2 = 100)
pib_nominal = datos[
    (datos['Transaction'] == 'Gross domestic product') &
    (datos['PRICE_BASE'] == 'V')
][['Reference area', 'TIME_PERIOD', 'OBS_VALUE']].rename(columns={'OBS_VALUE': 'pib_nominal'})

pib = pd.merge(pib_nominal, pib_real, on=['Reference area', 'TIME_PERIOD'], how='inner')
pib['deflactor'] = pib['pib_nominal'] / pib['OBS_VALUE'] * 100

df_unido = pd.merge(
    df_unido,
    pib[['Reference area', 'TIME_PERIOD', 'deflactor']],
    on=['Reference area', 'TIME_PERIOD'],
    how='inner'
)

base_def = df_unido[df_unido['TIME_PERIOD'] == '2016-Q2'].set_index('Reference area')['deflactor']
df_unido['deflactor_base_2016'] = (
    df_unido['deflactor'] / df_unido['Reference area'].map(base_def)
) * 100

df_unido = df_unido.drop(columns=['deflactor'])
df_unido = df_unido.sort_values(by=['Reference area', 'TIME_PERIOD'])
df_unido.to_csv('panel_ocde_limpio.csv', index=False)

# 5. Periodo de entrenamiento (2000-Q1 a 2012-Q4) y validación (2013-Q1 a 2016-Q2)
fitting_period_UK = df_unido[
    (df_unido['TIME_PERIOD'] >= '2000') &
    (df_unido['TIME_PERIOD'] < '2013') &
    (df_unido['Reference area'] == 'United Kingdom')
]
fitting_period = df_unido[
    (df_unido['TIME_PERIOD'] >= '2000') &
    (df_unido['TIME_PERIOD'] < '2013') &
    (df_unido['Reference area'] != 'United Kingdom')
]

validation_period_UK = df_unido[
    (df_unido['TIME_PERIOD'] >= '2013') &
    (df_unido['TIME_PERIOD'] <= '2016-Q2') &
    (df_unido['Reference area'] == 'United Kingdom')
]
validation_period = df_unido[
    (df_unido['TIME_PERIOD'] >= '2013') &
    (df_unido['TIME_PERIOD'] <= '2016-Q2') &
    (df_unido['Reference area'] != 'United Kingdom')
]

# 6. Predictores y matrices X1, X0, Y1_pre, Y0_pre (todo en indice_pib_pc)
# Siguiendo la literatura sobre controles sintéticos penalizados (Abadie, 2021; Abadie y L'Hour, 2021), 
# se introduce un término de regularización $L_2$ ($\lambda \sum W_j^2$) en la optimización de los pesos del donor pool para evitar 
# la sobreconcentración en un único país (Estados Unidos) y mejorar la estabilidad del contrafactual de cara al análisis de robustez leave-one-out

predictores = ['indice_pib_pc', 'apertura_comercial', 'inversion_pct_pib', 'deflactor_base_2016']

X1 = fitting_period_UK[predictores].mean().to_numpy(dtype=float)
Y1_pre = fitting_period_UK.sort_values('TIME_PERIOD')['indice_pib_pc'].to_numpy(dtype=float)

X0_df = fitting_period.groupby('Reference area')[predictores].mean().T
donor_pool = X0_df.columns.to_list()
X0 = X0_df.to_numpy(dtype=float)
Y0_pre = (
    fitting_period
    .pivot(index='TIME_PERIOD', columns='Reference area', values='indice_pib_pc')
    .sort_index()
    .reindex(columns=donor_pool)
    .to_numpy(dtype=float)
)

# Pesos iniciales de predictores (inversa de la varianza)
matriz_completa = np.column_stack((X1, X0))
varianza = np.var(matriz_completa, axis=1)
V = np.where(varianza > 0, 1 / varianza, 1)

# Parámetro de regularización L2 (controla cuánto castigamos concentrar peso en 1 país)
LAMBDA_L2 = 0.5  

def func_obj(W, X1, X0, V, lmbda=LAMBDA_L2):
    diferencia = X1 - X0 @ W
    penalizacion = lmbda * np.sum(W ** 2)
    return np.sqrt(np.sum(V * (diferencia ** 2))) + penalizacion

def obtener_W(V, X1, X0, lmbda=LAMBDA_L2):
    J = X0.shape[1]
    restricciones = {'type': 'eq', 'fun': lambda W: np.sum(W) - 1}
    limites = [(0, 1) for _ in range(J)]
    w_inicial = np.full(J, 1 / J)

    resultado = minimize(
        func_obj,
        w_inicial,
        args=(X1, X0, V, lmbda),
        method='SLSQP',
        bounds=limites,
        constraints=restricciones,
        options={'ftol': 1e-10, 'maxiter': 1000}
    )
    return resultado.x

# 7. Segundo nivel de optimización híbrida (búsqueda global Dirichlet + refinamiento Nelder-Mead)
k = X1.shape[0]
v_inicial = V / np.sum(V)

def func_obj_V(V, X1, X0, Y1_pre, Y0_pre):
    V_norm = V / np.sum(V) if np.sum(V) > 0 else V
    W_v = obtener_W(V_norm, X1, X0)
    error_Y = Y1_pre - Y0_pre @ W_v
    return np.sum(error_Y ** 2)

rng = np.random.default_rng(42)
mejor_V = v_inicial.copy()
error_inicial = func_obj_V(v_inicial, X1, X0, Y1_pre, Y0_pre)
mejor_error = error_inicial

for _ in range(500):
    v_cand = rng.dirichlet(np.ones(k))
    err = func_obj_V(v_cand, X1, X0, Y1_pre, Y0_pre)
    if err < mejor_error:
        mejor_error = err
        mejor_V = v_cand

print(f"Error inicial (inversa varianza): {error_inicial:.2f}")
print(f"Mejor error tras búsqueda global: {mejor_error:.2f}")

def func_obj_V_penalizada(V, X1, X0, Y1_pre, Y0_pre):
    if np.any(V < 0) or np.sum(V) <= 0:
        return 1e12
    V_norm = V / np.sum(V)
    W_v = obtener_W(V_norm, X1, X0)
    return np.sum((Y1_pre - Y0_pre @ W_v) ** 2)

res_V = minimize(
    func_obj_V_penalizada,
    mejor_V,
    args=(X1, X0, Y1_pre, Y0_pre),
    method='Nelder-Mead',
    options={'maxiter': 200}
)

# Nos quedamos con el mejor entre Nelder-Mead y la búsqueda global
if res_V.fun < mejor_error:
    V_opt = res_V.x / np.sum(res_V.x)
    error_final = res_V.fun
else:
    V_opt = mejor_V / np.sum(mejor_V)
    error_final = mejor_error

W_opt = obtener_W(V_opt, X1, X0)

print(f"Error final tras Nelder-Mead    : {error_final:.2f}")
print("\n--- Pesos de predictores (V*) ---")
for pred, v in zip(predictores, V_opt):
    print(f"{pred}: {v:.4f}")

print("\n--- Pesos de donantes (W*) ---")
for donor, w in zip(donor_pool, W_opt):
    if w > 0.001:
        print(f"{donor}: {w:.3f}")

# 8. Evaluación MSPE / RMSPE en entrenamiento y validación (todo en indice_pib_pc)
error_pre = Y1_pre - (Y0_pre @ W_opt)
mspe_pre = np.mean(error_pre ** 2)
rmspe_pre = np.sqrt(mspe_pre)

Y1_val = validation_period_UK.sort_values('TIME_PERIOD')['indice_pib_pc'].to_numpy(dtype=float)
Y0_val = (
    validation_period
    .pivot(index='TIME_PERIOD', columns='Reference area', values='indice_pib_pc')
    .sort_index()
    .reindex(columns=donor_pool)
    .to_numpy(dtype=float)
)

error_val = Y1_val - (Y0_val @ W_opt)
mspe_val = np.mean(error_val ** 2)
rmspe_val = np.sqrt(mspe_val)

print(f"\nEntrenamiento (2000-2012) -> MSPE: {mspe_pre:.2f} | RMSPE: {rmspe_pre:.2f}")
print(f"Validación (2013-2016Q2)  -> MSPE: {mspe_val:.2f} | RMSPE: {rmspe_val:.2f}")

# 9. Gráfica

Y1_full = (
    df_unido[df_unido['Reference area'] == 'United Kingdom']
    .sort_values('TIME_PERIOD')
    .set_index('TIME_PERIOD')['indice_pib_pc']
)

Y0_full_df = (
    df_unido[df_unido['Reference area'] != 'United Kingdom']
    .pivot(index='TIME_PERIOD', columns='Reference area', values='indice_pib_pc')
    .sort_index()
    .reindex(columns=donor_pool)
)

fechas_comunes = Y1_full.index.intersection(Y0_full_df.index)
Y1_plot = Y1_full.loc[fechas_comunes]
Y_sint_plot = pd.Series(Y0_full_df.loc[fechas_comunes].to_numpy(dtype=float) @ W_opt, index=fechas_comunes)

fig, ax = plt.subplots(figsize=(11, 6))

ax.plot(Y1_plot.index, Y1_plot.values, color='#1f77b4', linestyle='-', linewidth=2.2, label='Reino Unido (real)')
ax.plot(Y_sint_plot.index, Y_sint_plot.values, color='#444444', linestyle='--', linewidth=2.0, label='Reino Unido sintético')


inicio_val = '2013-Q1'
fin_val = '2016-Q2'
if inicio_val in Y1_plot.index and fin_val in Y1_plot.index:
    ax.axvspan(inicio_val, fin_val, color='gray', alpha=0.2, zorder=0, label='Periodo de validación')


if '2016-Q2' in Y1_plot.index:
    ax.axvline(x='2016-Q2', color='red', linestyle='-', linewidth=1.8, label='Referéndum Brexit (2016-Q2)')

ticks_q1 = [f for f in fechas_comunes if f.endswith('Q1')]
etiquetas_anios = [f[:4] for f in ticks_q1]
ax.set_xticks(ticks_q1[::2])
ax.set_xticklabels(etiquetas_anios[::2])

ax.set_ylabel('PIB per cápita (base 2016-Q2 = 100)', fontsize=11)
ax.set_xlabel('Año', fontsize=11)
ax.set_title('Impacto del Brexit en el PIB per cápita: Reino Unido vs. Control Sintético (En validación)', fontsize=13, fontweight='bold')
ax.legend(frameon=True, loc='upper left')
ax.grid(axis='y', linestyle=':', alpha=0.6)

ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)

plt.tight_layout()
plt.savefig("grafico_brexit.png", dpi=300)
plt.show()