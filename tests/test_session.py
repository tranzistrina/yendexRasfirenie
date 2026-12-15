import tempfile,unittest,io,base64
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from server import create_app
class SessionTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.c=create_app(self.root).test_client()
        self.h={"Host":"127.0.0.1:59924","Authorization":"Bearer "+(self.root/"local_data"/"key").read_text()}
    def tearDown(self):self.temp.cleanup()
    def post(self,path,p):return self.c.post("/api/session/"+path,json=p,headers=self.h)
    def get(self,path):return self.c.get("/api/session/"+path,headers=self.h)
    def start(self):return self.post("start",{"minutes":5}).json["id"]
    def test_requires_session(self):
        self.assertEqual(self.post("enqueue",{"urls":["https://example.com/"]}).status_code,409)
        self.assertEqual(self.post("start",{"minutes":100}).status_code,400)
    def test_batch_and_capture(self):
        sid=self.start()
        self.assertEqual(self.post("start",{"minutes":5}).status_code,409)
        ids=self.post("enqueue",{"urls":["https://example.com/a","https://example.com/b"]}).json["job_ids"]
        j=self.post("claim",{"id":sid}).json["job"];self.assertEqual(j["id"],ids[0])
        self.assertIsNone(self.post("claim",{"id":sid}).json["job"])
        buf=io.BytesIO();Image.new("RGB",(200,100),"white").save(buf,format="JPEG")
        result={"id":sid,"job_id":j["id"],"lease":j["lease"],"page":{"url":"https://example.com/a","title":"A","text":"Price","products":[{"name":"Pendant","price":"500"}],"evidence":[{"widget":"webPrice","text":"500 ₽"}]},"screenshot":"data:image/jpeg;base64,"+base64.b64encode(buf.getvalue()).decode()}
        r=self.post("result",result);self.assertEqual(r.status_code,200)
        c=self.c.get("/api/captures/"+r.json["capture_id"],headers=self.h).json
        self.assertTrue(c["screenshot"]);self.assertEqual(c["page"]["products"][0]["price"],"500")
        self.assertEqual(self.post("result",result).status_code,409)
        self.assertEqual(self.post("claim",{"id":sid}).json["job"]["id"],ids[1])
    def test_stop_and_expiry(self):
        sid=self.start();self.post("enqueue",{"urls":["https://example.com/"]})
        self.post("stop",{"id":sid});self.assertFalse(self.get("status").json["active"])
        self.assertEqual(self.post("claim",{"id":sid}).status_code,409)
        self.assertEqual(self.get("jobs").json["jobs"][0]["status"],"cancelled")
        with patch("session_api.time.time",return_value=1000):sid=self.start()
        with patch("session_api.time.time",return_value=1301):
            self.assertFalse(self.get("status").json["active"])
            self.assertEqual(self.post("claim",{"id":sid}).status_code,409)
    def test_url_and_options(self):
        self.start()
        for u in ["file:///etc/passwd","chrome://settings","http://localhost/","http://127.0.0.1/","http://192.168.1.1/","https://user:pass@example.com/"]:
            self.assertEqual(self.post("enqueue",{"urls":[u]}).status_code,400)
        self.assertEqual(self.post("enqueue",{"urls":["https://example.com/"],"scrolls":9}).status_code,400)
if __name__=="__main__":unittest.main()
