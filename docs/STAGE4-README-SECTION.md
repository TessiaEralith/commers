## Этап 4. Jupyter Notebook

В `jupyter/notebooks/01_ecommerce_analysis.ipynb` находится исследование данных интернет-магазина на основе ClickHouse. Ноутбук включает проверку качества данных, аналитику минутных агрегатов, динамику заказов и выручки, анализ категорий и маркетинговых каналов, показатели доставки, поиск синтетических аномалий и автоматические наблюдения. Построены четыре графика на Matplotlib.

Открой `http://localhost:8888`, авторизуйся токеном `JUPYTER_TOKEN` из `.env`, перейди в `work/notebooks`, открой `01_ecommerce_analysis.ipynb` и выполни **Kernel → Restart Kernel and Run All Cells**. Ноутбук использует последние семь дней данных в UTC и проверяет поступление заказов за последние пять минут.

Проверка формата ноутбука и синтаксиса его Python-ячеек:

```bash
python scripts/check_stage4.py
python -m unittest discover -s tests -p "test_notebook_contract.py" -v
```
