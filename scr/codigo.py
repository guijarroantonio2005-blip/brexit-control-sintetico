import pandas as pd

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
df_unido.to_csv('panel_ocde_limpio.csv', index=False)