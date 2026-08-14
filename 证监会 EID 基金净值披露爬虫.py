import sys
import time
import argparse
import requests
import datetime
import json
import pandas as pd
import logging

# 配置基础日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


class FundNavSpider:
    """证监会 EID 基金净值披露爬虫"""

    API_URL = "http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do"

    HEADERS = {
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": "http://eid.csrc.gov.cn/fund/disclose/index.html",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/150.0.0.0 Safari/537.36 Edg/150.0.0"
        ),
        "X-Requested-With": "XMLHttpRequest",
    }

    def __init__(self, start_date, end_date):
        self.start_date = start_date  # YYYY-MM-DD
        self.end_date = end_date      # YYYY-MM-DD
        self.df = None

    def crawl(self):
        """调用EID净值接口，返回原始 dict 列表"""
        page_size = 300
        start = 0
        all_data = []  
        start_date = self.start_date
        end_date = self.end_date
        code = short_code

        # n = 0
        while True:
            # n +=1
            # if n >= 4:
            #     break
            ao_data = [
                {"name": "sEcho", "value": "1"},
                {"name": "iColumns", "value": "5"},
                {"name": "sColumns", "value": ""},
                {"name": "iDisplayStart", "value": str(start)},
                {"name": "iDisplayLength", "value": str(page_size)},
                {"name": "mDataProp_0", "value": "fund1"},
                {"name": "mDataProp_1", "value": "fund1"},
                {"name": "mDataProp_2", "value": "fund1"},
                {"name": "mDataProp_3", "value": "fund1"},
                {"name": "mDataProp_4", "value": "valuationDate"},
                {"name": "fundType", "value": ""},
                {"name": "fundCompanyShortName", "value": ""},
                {"name": "fundCode", "value": str(code)},
                {"name": "fundName", "value": ""},
                {"name": "startDate", "value": start_date},
                {"name": "endDate", "value": end_date},
            ]
            params = {"aoData": json.dumps(ao_data)}

            try:
                resp = requests.get(
                    self.API_URL,
                    params=params,
                    headers=self.HEADERS,
                    timeout=30,
                    verify=True,
                )
                resp.raise_for_status()
            except requests.RequestException as e:
                logger.error(f"EID API request failed: {e}")
                raise

            try:
                body = resp.json()
            except ValueError:
                logger.error(f"JSON parse failed, raw text[:500]: {resp.text[:500]}")
                raise

            records = body.get("aaData", [])
            if not records:
                logger.warning(f"偏移量{start}: 服务器返回空数据，停止翻页")
                break

            all_data.extend(records)
            logger.info(f"偏移量{start}: 获取到{len(records)}条记录")

            total = body.get("iTotalRecords", 0)
            display_total = body.get("iTotalDisplayRecords", 0)

            logger.info(
                f"偏移量{start}: 本页{len(records)}条, 累计{len(all_data)}条, "
                f"iTotalRecords={total}, iTotalDisplayRecords={display_total}"
            )

            if display_total and len(all_data) >= display_total:
                logger.info("已达到过滤后总数，停止翻页")
                break

            start += page_size
            time.sleep(6)

        logger.info(f"EID API 共返回 {len(all_data)} 条基金净值数据")
        return all_data

    def process(self, raw_data):
        """原始 JSON → 标准 DataFrame"""
        if not raw_data:
            logger.warning("No data to process")
            self.df = pd.DataFrame()
            return

        # json_normalize 会自动把嵌套字段拍平，比如 fund.fundType.code、classification.code
        df = pd.json_normalize(raw_data)

        # 重命名关键字段，让列名更易读
        col_map = {
            "code": "fund_code",
            "shortName": "fund_name",
            "valuationDate": "nav_date",
            "shareNetValue": "unit_nav",
            "totalNetValue": "acc_nav",
            "classification.code": "classification_code",
            "fund.fundType.code": "fund_type",
            "fund.idStr": "fund_id",
            "fund.operationType.code": "operation_type",
            "uploadInfoDetail.idStr": "upload_detail_id",
            "uploadInfoDetail.yearSevenDayYieldRate": "yearSevenDayYieldRate",
        }
        df = df.rename(columns=col_map)

        if "nav_date" in df.columns:
            df["nav_date"] = df["nav_date"].astype(str).str.replace("-", "")

        for col in ["unit_nav", "acc_nav", "daily_return", "daily_return_pct"]:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        df["datekey"] = df["nav_date"]
        df["update_time"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # 只保留需要的列
        target_cols = [
            "datekey", "idStr",
            "fund_code", "fund_name", "classification_code",
            "fund_id", "upload_detail_id",
            "unit_nav", "acc_nav", "gainPer","yearSevenDayYieldRate", "update_time",
        ]
        existing_cols = [c for c in target_cols if c in df.columns]
        df = df[existing_cols]

        logger.info(f"Processed {len(df)} rows, columns: {list(df.columns)}")
        self.df = df
        self.df.to_csv(r"C:\Users\dyx\Desktop\AutoDataWriter.csv", index=False, encoding="utf-8-sig")


    def main(self):
        logger.info(f"=== FundNavSpider START, {self.start_date} ~ {self.end_date} ===")
        raw = self.crawl()
        self.process(raw)
        # 调试阶段先打印结果，不写入数据库
        print("\n===== 清洗后数据预览 =====")
        print(self.df.head(10))
        print(f"总数据量: {len(self.df)} 行")
        logger.info(f"=== FundNavSpider DONE, {self.start_date} ~ {self.end_date} ===")
        # self.save()
        # self.check()
        logger.info(f"=====FundNavSpider Done, {self.start_date} ~ {self.end_date} =====")

if __name__ == "__main__":
    short_code = ""

    parser = argparse.ArgumentParser(description="爬取证监会基金净值数据")
    parser.add_argument(
        "date", nargs="?", default=None,
        help="查询日期 YYYYMMDD，爬当天数据。例：python test.py 20260803",
    )
    parser.add_argument("-s", "--start", help="开始日期 YYYYMMDD，例：20260804")
    parser.add_argument("-e", "--end", help="结束日期 YYYYMMDD，例：20260806")
    args = parser.parse_args()

    def to_dash(s):
        """YYYYMMDD → YYYY-MM-DD"""
        return datetime.datetime.strptime(s, "%Y%m%d").strftime("%Y-%m-%d")

    # 参数组合校验
    if args.date and (args.start or args.end):
        parser.error("位置日期参数不能和 -s/-e 同时使用")
    if (args.start is None) != (args.end is None):
        parser.error("-s 和 -e 必须成对出现")

    if args.start and args.end:
        start_d = datetime.datetime.strptime(args.start, "%Y%m%d")
        end_d = datetime.datetime.strptime(args.end, "%Y%m%d")
        if end_d < start_d:
            parser.error("结束日期不能早于开始日期")
        start = to_dash(args.start)
        end = to_dash(args.end)
    elif args.date:
        start = to_dash(args.date)
        end = start
    else:
        today = datetime.date.today()
        start = today.strftime("%Y-%m-%d")
        end = start

    spider = FundNavSpider(start, end)
    spider.main()
