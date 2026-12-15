import tempfile,unittest,io,base64,json
from pathlib import Path
from PIL import Image
from server import create_app
class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.app=create_app(self.root)
        self.c=self.app.test_client()
        self.key=(self.root/"local_data"/"key").read_text()
        self.h={"Host":"127.0.0.1:59924","Authorization":"Bearer "+self.key}
        self.payload={"page":{"url":"https://example.com/item","title":"Test","text":"Example","links":[{"url":"https://example.com/info","text":"Info"}]},"screenshot":None}
    def tearDown(self):self.temp.cleanup()
    def test_auth(self):
        self.assertEqual(self.c.get("/api/captures",headers={"Host":"127.0.0.1:59924"}).status_code,401)
        self.assertEqual(self.c.get("/api/captures",headers={**self.h,"Host":"evil.example"}).status_code,403)
    def test_capture(self):
        r=self.c.post("/api/captures",json=self.payload,headers=self.h)
        self.assertEqual(r.status_code,201)
        cid=r.json["id"]
        self.assertEqual(self.c.get("/api/captures/"+cid,headers=self.h).json["page"]["text"],"Example")
        self.assertEqual(len(self.c.get("/api/captures",headers=self.h).json),1)
    def test_screenshot(self):
        buf=io.BytesIO();Image.new("RGB",(200,100),"white").save(buf,format="JPEG")
        self.payload["screenshot"]="data:image/jpeg;base64,"+base64.b64encode(buf.getvalue()).decode()
        r=self.c.post("/api/captures",json=self.payload,headers=self.h)
        self.assertEqual(r.status_code,201)
        self.assertEqual(self.c.get("/api/captures/"+r.json["id"]+"/screenshot",headers=self.h).mimetype,"image/jpeg")
    def test_reject(self):
        for url in ["file:///etc/passwd","https://example.com/?token=secret","https://user:pass@example.com/","http://localhost/"]:
            self.payload["page"]["url"]=url
            self.assertEqual(self.c.post("/api/captures",json=self.payload,headers=self.h).status_code,400)
if __name__=="__main__":unittest.main()
