import pandas as pd
import numpy as np
from scipy.optimize import minimize

datos = pd.read_csv("data/raw/oecd_gdp_components.csv")
poblacion = pd.read_csv("data/raw/oecd_population.csv")

# Vamos a limpiar los datos, para ellos quiero separar los datos y que las columnas sean las medidas económicas y las filas sean los países

pib_real = datos[
    (datos['Transaction'] == 'Gross domestic product') &
    (datos['PRICE_BASE'] == 'L')
][['Reference area', 'TIME_PERIOD', 'OBS_VALUE']]

# Calculemos el PIB per cápita, para ello debemos de dividir el PIB entre la población, limpiemos los datos de la población

pob = poblacion[['Reference area', 'TIME_PERIOD', 'OBS_VALUE']]
pob_ordenado =  pob.sort_values(by='Reference area')

df_unido = pd.merge(pib_real, pob_ordenado, on=['Reference area', 'TIME_PERIOD'], how='inner', suffixes=('_pib', '_pob'))
df_unido['pib_per_capita']= df_unido['OBS_VALUE_pib']/df_unido['OBS_VALUE_pob']

# Veamos que paises tenemos y cuantos trimestres tiene cada pais

print(df_unido['Reference area'].value_counts().sort_index())

# Vemos que Rusia y Japón no tienen todos los trimestres por lo tanto los eliminamos del data_frame

df_unido = df_unido.groupby('Reference area').filter(lambda x: len(x)==100)

print("Total países:", df_unido['Reference area'].nunique())
print(df_unido['Reference area'].value_counts().unique())  # Debe imprimir [100]

# PIB real per cápita expresada en moneda local 

# 2000Q1 = 100

base_2000_q1 = (df_unido[df_unido['TIME_PERIOD'] == '2000-Q1'].set_index('Reference area')['pib_per_capita'])
df_unido['indice_pib_pc'] = (
    df_unido['pib_per_capita'] / df_unido['Reference area'].map(base_2000_q1)
) * 100

# Ya tenemos el pib per capita expresado en moneda local.
# Ahora vamos a añadir en nuestro data frame los datos de apertura comercial ((Imports + Exports) / PIB) * 100, inversión (gross capital formation) e inflación
# Para la inflacion (PIB PRECIO CORRIENTES / PIB VOLUMENES ENCADENADOS) * 100

inversion = datos[
    (datos['Transaction'] == 'Gross capital formation') &
    (datos['PRICE_BASE'] == 'L')
][['Reference area', 'TIME_PERIOD', 'OBS_VALUE']].rename(columns={'OBS_VALUE' : 'inversion'})

df_unido = pd.merge(df_unido, inversion, on=['Reference area', 'TIME_PERIOD'], how='inner')

importacion = datos[
    (datos['Transaction'] == 'Imports of goods and services') &
    (datos['PRICE_BASE'] == 'L')
][['Reference area', 'TIME_PERIOD', 'OBS_VALUE']].rename(columns={'OBS_VALUE':'importacion'})

exportacion = datos[
    (datos['Transaction'] == 'Exports of goods and services') &
    (datos['PRICE_BASE'] == 'L')
][['Reference area', 'TIME_PERIOD', 'OBS_VALUE']].rename(columns={'OBS_VALUE':'exportacion'})

comercio = pd.merge(
    importacion, 
    exportacion, 
    on=['Reference area', 'TIME_PERIOD'], 
    how='inner'
)

comercio = pd.merge(
    comercio,
    df_unido[['Reference area', 'TIME_PERIOD', 'OBS_VALUE_pib']],
    on=['Reference area', 'TIME_PERIOD'],
    how='inner'
)

comercio['apertura_comercial'] = (comercio['importacion'] + comercio['exportacion']) / comercio['OBS_VALUE_pib'] * 100

df_unido = pd.merge(
    comercio,
    df_unido,
    on=['Reference area', 'TIME_PERIOD'],
    how='inner'
)

conteo = df_unido['Reference area'].value_counts()

# Ver países con un número distinto de 100
print(conteo[conteo != 100])

# Vamos a eliminar Chile de nuestro data set

df_unido = df_unido[df_unido['Reference area'] != 'Chile']

print(df_unido['Reference area'].value_counts().unique())

# Por último vamos a computar el deflactor del PIB

pib_nominal = datos[
    (datos['Transaction'] == 'Gross domestic product') &
    (datos['PRICE_BASE'] == 'V')
][['Reference area', 'TIME_PERIOD', 'OBS_VALUE']].rename(columns={'OBS_VALUE':'pib_nominal'})

pib = pd.merge(
    pib_nominal,
    pib_real,
    on=['Reference area', 'TIME_PERIOD'],
    how='inner'
)

pib['deflactor'] = pib['pib_nominal'] / pib['OBS_VALUE'] * 100

df_unido = pd.merge(
    df_unido,
    pib[['Reference area', 'TIME_PERIOD', 'deflactor']],
    on=['Reference area', 'TIME_PERIOD'],
    how='inner'
)

print(f"Valores añadiendo deflactor: {df_unido['Reference area'].value_counts().unique()}")

# Elegimos un año base 2000-Q1 = 100 para el deflactor

base_def = (
    df_unido[df_unido['TIME_PERIOD'] == '2000-Q1']
    .set_index('Reference area')['deflactor']
)
df_unido['deflactor_base_2000'] = (
    df_unido['deflactor'] / df_unido['Reference area'].map(base_def)
) * 100

df_unido = df_unido.drop(columns=['deflactor'])
df_unido = df_unido.sort_values(by=['Reference area', 'TIME_PERIOD'])
df_unido.to_csv('panel_ocde_limpio.csv', index=False)

# Tenemos el csv limpio y como nos interesa, hablemos de la teoría

# El modelo de control sintético utiliza un periodo de entrenamiento, como comento en la bibliografía debe de haber un periodo grande a la intervención ya que 
# el sesgo del estimador es inversamente proporcional al número de preiodos previos a la intervención
#En nuestro caso el periodo de entrenamiento empieza en 2000q1 y termina en 2013q4
#Como en nuestro csv el trimestre empieza con el número de año podemos usar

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


# En la teoría también existe un periodo de validación, en nuestro caso será desde 2013-Q1 hasta 2016-Q2

validation_period = df_unido[
    (df_unido['TIME_PERIOD'] >= '2013') & 
    (df_unido['TIME_PERIOD'] < '2016-Q2') &
    (df_unido['Reference area'] != 'United Kingdom')
]

# Ahora determinemos los predictores y calculemos su media. Tanto para el pais tratado y los donor pool
# Usaremos la notacion que usa Abadie

predictores = ['indice_pib_pc', 'apertura_comercial', 'inversion', 'deflactor_base_2000']
# Calculamos la media para que cada pais tenga un dato representativo para darle un peso. Además de evitar el over-fitting
# Pais tratado, UK
# X1 tiene tamaño (k, 1)

X1 = fitting_period_UK[predictores].mean().to_numpy(dtype=float)

# Donor pool
# X0 tiene tamaño (k, J), siendo J los donor pool y k el número de predictores (para obtener esa matriz necesitamos la traspuesta)

X0_df = fitting_period.groupby('Reference area')[predictores].mean().T
donor_pool = X0_df.columns.to_list()
X0 = X0_df.to_numpy(dtype=float)

# Debemos de encontrar el vector de pesos que minimieza la distancia entre el UK y el UK_sintético
# Para ello dbemos reescalar las variables predictoras, usando la inversa de la varianza

matriz_completa = np.column_stack((X1, X0))
varianza = np.var(matriz_completa, axis=1)

# Calculamos el conjunto de pesos que deciden qué variables tienen más importancia (peso relativo de los predictores)

V = np.where(varianza > 0, 1 / varianza, 1) # Si la varianza es 0 le damos valor 1

# Definimos la función objetivo

def func_obj(W, X1, X0, V):
    diferencia = X1 - X0 @ W
    return np.sqrt(np.sum(V * (diferencia ** 2)))

J = X0.shape[1]

# Restricciones 

restricciones = {'type' : 'eq', 'fun': lambda W: np.sum(W) - 1}
limites = [(0,1) for _ in range(J)]
w_inicial = np.full(J, 1/J)

resultado = minimize(
    func_obj,
    w_inicial,
    args=(X1, X0, V),
    method='SLSQP',
    bounds=limites,
    constraints=restricciones,
    options={'ftol': 1e-10, 'maxiter': 1000} # Para la tolerancia y el número de iteraciones máximas
)

W = resultado.x

for donor, w in zip(donor_pool, W):
    if w > 0.001:
        print(f'{donor}: {w: .3f}')

# Ahora, vamos a encontrar los pesos óptimos de los predictores qye genrean unos pesos de los países donantes que 
# minimizan el error de predicción de la variable resultado en el periodo de intervención
# Tomando el mismo V (la inversa de la varianza)

k = X1.shape[1]
restricciones_V = {'type': 'eq', 'fun': lambda V: np.sum(V) - 1}
limites_V = [(0, 1) for _ in range(k)]
