# recipe/terraform.lock.hcl — the provider lock for the pinned recipe (T026).
#
# The upstream recipe (recipe/recipe.lock, commit 02854da7) ships no lock
# file; Constitution II requires one, so sopctl generates and commits it.
# It was produced with the image's pinned terraform (1.17.3, image/tools.lock)
# against soperator/installations/example of the pinned recipe, on 2026-12-08:
#
#   terraform init -backend=false        # installs the example's modules
#   terraform providers lock \
#       -platform=linux_amd64 -platform=linux_arm64
#
# Every provider therefore carries both an linux_amd64 and a linux_arm64
# `h1:` hash, and the image build (T027) mirrors exactly these versions with
# `terraform providers mirror`, so `init` inside the container is offline,
# reproducible and locked.
#
# Regenerate the same way after any re-pin of the recipe commit; the file is
# then re-committed as one explicit change (the version pins move with it).
# The body below is terraform's own output; keep it verbatim apart from this
# header.

# This file is maintained automatically by "terraform init".
# Manual edits may be lost in future updates.

provider "registry.terraform.io/dstaroff/units" {
  version     = "1.1.1"
  constraints = ">= 1.1.1"
  hashes = [
    "h1:YapTW2vqCGS8cPikkFuY2KYPoFP84tZN0xzbtWvzfkA=",
    "h1:q17LbZjXc/fh3dvYQqXRnwjQjfMveDHLzCvTqwYvHAI=",
    "zh:017697cf158e79a7d512673452829d068807a8411d048ac526e6626bea684967",
    "zh:0cc1be92f69f0072261f6996e58ab5247b2daf126e1f1690c68665b458afb920",
    "zh:1db2551db5ac27e8622ea5f61effe605ad0409c6d7aa26bd585942efb714bb0b",
    "zh:1f80d8df268c1727f9c24f8f01ed1092008d0a62326d0236af44e4f449a770da",
    "zh:350647b46ff6a63eb12fa10ffe69c718629371dde5ea67ec9106d679b0659f0a",
    "zh:4c68e6c4505f519afed4baeb6fcb04adb0fc6af589a912520b781c9c5f1d0fac",
    "zh:5ce682502bc35e3f84e3f6ccb666f64c4d706e07d776b315188bce47b14b0e55",
    "zh:6820ee7e2b8915d72490e9f49b9eaa1cce6952c8364dea4fb9b26314ae91dc85",
    "zh:6f5381a2c56abec169534c96c71f804a94e13ceb9a4e287da72b5a630aacb8be",
    "zh:7293f506f2c111c67bfb9b254b142ade2db82081c9f07f2422037443fe900f2b",
    "zh:890df766e9b839623b1f0437355032a3c006226a6c200cd911e15ee1a9014e9f",
    "zh:a66d6ed058d553b952963c0f7b57f85e9996062403b3593d41c189b6e23215ea",
    "zh:b3057372f0b16f4168917cbb6a687e619af1423c09493be98080c7104dcc5ce8",
    "zh:b49404d8205ba92c9581bd8f1ad5dbe86a98a20783c2981a97cd143fc07e6d37",
    "zh:d1a6fa4b0db70c67b7218e1a83ddee58170e384d2905979fb1327a53847112c1",
  ]
}

provider "registry.terraform.io/fluxcd/flux" {
  version     = "1.10.1"
  constraints = ">= 1.5.0, >= 1.7.0"
  hashes = [
    "h1:M1KY4IrTp8iKqCD1ucFdsdnCgCx6zCYLbRlI9bDrxdA=",
    "h1:efg6ThA2QyE7tz1540ZS74oaPwGlzxdR1GDXs6e287M=",
    "zh:04384f991f605d80482a308855261c44f34f4d1e7939460d5392e0b0dbf86021",
    "zh:13c9e67ebe53b2ed935afc0f0711a029c98241ef915f65dcb75d7b7e295d537b",
    "zh:23dad0316ddb369808943f6f6b78653113f42a55ee51394a4126df84cb383df1",
    "zh:63c6f28f6cfbc68883f582d813390db8330ab10a572ac0b5d6a0ae9f8678a860",
    "zh:794bd2857be95db8211ee555b5187f6e410b2a6a147fa931b6af8a3494e256b3",
    "zh:831ce2e9d3878ee46749c7908699a606699f1599dff741d2a6a702ced8cb235d",
    "zh:b33f526c9aae182a5317370a46bbfdfa4d1dfe222d1669a270957ee5a4062c2f",
    "zh:e3fc04c5d1dda3eca7964673ef331f91975ccd00bdee6970feb44aa78d14830a",
    "zh:ef30a7eb1ef394b38135854b6b34613313eb781be9f8e3df3f275ab894a94842",
    "zh:f3a8ace4f6c24eb4903ca987039043c69002c9f59a96de3239b5560081414663",
    "zh:f518c572c9806e1285ba82d33a6f65fa989383c2a5baba2398867b8038b91f2d",
  ]
}

provider "registry.terraform.io/hashicorp/helm" {
  version     = "2.17.0"
  constraints = "< 3.0.0"
  hashes = [
    "h1:If79Gw54AMearm13Sk9RmWuDesCQQMUtmlJXXqISxfU=",
    "h1:K5FEjxvDnxb1JF1kG1xr8J3pNGxoaR3Z0IBG9Csm/Is=",
    "zh:06fb4e9932f0afc1904d2279e6e99353c2ddac0d765305ce90519af410706bd4",
    "zh:104eccfc781fc868da3c7fec4385ad14ed183eb985c96331a1a937ac79c2d1a7",
    "zh:129345c82359837bb3f0070ce4891ec232697052f7d5ccf61d43d818912cf5f3",
    "zh:3956187ec239f4045975b35e8c30741f701aa494c386aaa04ebabffe7749f81c",
    "zh:66a9686d92a6b3ec43de3ca3fde60ef3d89fb76259ed3313ca4eb9bb8c13b7dd",
    "zh:88644260090aa621e7e8083585c468c8dd5e09a3c01a432fb05da5c4623af940",
    "zh:a248f650d174a883b32c5b94f9e725f4057e623b00f171936dcdcc840fad0b3e",
    "zh:aa498c1f1ab93be5c8fbf6d48af51dc6ef0f10b2ea88d67bcb9f02d1d80d3930",
    "zh:bf01e0f2ec2468c53596e027d376532a2d30feb72b0b5b810334d043109ae32f",
    "zh:c46fa84cc8388e5ca87eb575a534ebcf68819c5a5724142998b487cb11246654",
    "zh:d0c0f15ffc115c0965cbfe5c81f18c2e114113e7a1e6829f6bfd879ce5744fbb",
    "zh:f569b65999264a9416862bca5cd2a6177d94ccb0424f3a4ef424428912b9cb3c",
  ]
}

provider "registry.terraform.io/hashicorp/kubernetes" {
  version = "3.6.0"
  hashes = [
    "h1:SB6dUs/8CE6KWxLHZ1nIXhvuBmAdCTlRCrAbohtxlgo=",
    "h1:vgBOGF6Gqh47jSt0VEECv31kdcQN4oeV6Hwfx+uW/hw=",
    "zh:0b4bd8819243925ba473d917345ab0c4cbf0b6e008e80ecbe2523c712a6c4d5d",
    "zh:0c3cfac971725b2fa302189bedee61db3415e28557c8d121aa6d4556642afab1",
    "zh:0ddd8c9c8c7bdea18f88b2cfa5226f6e07745d68221091c5db4286455b7662db",
    "zh:18e981ab2fb6253097874d98d7d9ebf0289413cb8869abdb02842350bb973abf",
    "zh:1d1a0c067586be3c459587974dbb215c7546aba2a289bcf38e7c48cb5b380906",
    "zh:223a8fde7496f5d7fda395905a35d19f4acf2fdc17ec011517c15d874a3e50b7",
    "zh:22a52f73ce8a04eadea2603dc6e0ae275dd8b3b61251348d5498f63c3fa64349",
    "zh:27119545b82dca9d7f03767d86ecd877566a20a943506064ab8ae8cd6ab4ce89",
    "zh:6649ae174736904651f22c5e6a953ff0a6cdb873e265cefe59e1bf53bdb4a805",
    "zh:b5a11ac3f0f5654b3e2388588f9ded2b3d589ac4ecfb2b9ae23904fd67d43b4f",
    "zh:c94c36e33a4c9286ae36530082c351bab0bc7e309eefa5f3d79dbcd28f39a8d1",
    "zh:f569b65999264a9416862bca5cd2a6177d94ccb0424f3a4ef424428912b9cb3c",
    "zh:fceeeab29dec9b35a653870a85a087c33569ba80fbe7473c7a4d5232467061e7",
  ]
}

provider "registry.terraform.io/hashicorp/local" {
  version     = "2.5.3"
  constraints = "2.5.3"
  hashes = [
    "h1:1Nkh16jQJMp0EuDmvP/96f5Unnir0z12WyDuoR6HjMo=",
    "h1:836ukDqJMp3wnHO5XX1T4H14LcRhrrD8XxGh/WtqzCY=",
    "zh:284d4b5b572eacd456e605e94372f740f6de27b71b4e1fd49b63745d8ecd4927",
    "zh:40d9dfc9c549e406b5aab73c023aa485633c1b6b730c933d7bcc2fa67fd1ae6e",
    "zh:6243509bb208656eb9dc17d3c525c89acdd27f08def427a0dce22d5db90a4c8b",
    "zh:78d5eefdd9e494defcb3c68d282b8f96630502cac21d1ea161f53cfe9bb483b3",
    "zh:885d85869f927853b6fe330e235cd03c337ac3b933b0d9ae827ec32fa1fdcdbf",
    "zh:bab66af51039bdfcccf85b25fe562cbba2f54f6b3812202f4873ade834ec201d",
    "zh:c505ff1bf9442a889ac7dca3ac05a8ee6f852e0118dd9a61796a2f6ff4837f09",
    "zh:d36c0b5770841ddb6eaf0499ba3de48e5d4fc99f4829b6ab66b0fab59b1aaf4f",
    "zh:ddb6a407c7f3ec63efb4dad5f948b54f7f4434ee1a2607a49680d494b1776fe1",
    "zh:e0dafdd4500bec23d3ff221e3a9b60621c5273e5df867bc59ef6b7e41f5c91f6",
    "zh:ece8742fd2882a8fc9d6efd20e2590010d43db386b920b2a9c220cfecc18de47",
    "zh:f4c6b3eb8f39105004cf720e202f04f57e3578441cfb76ca27611139bc116a82",
  ]
}

provider "registry.terraform.io/nebius/nebius" {
  version     = "0.6.95"
  constraints = ">= 0.6.23"
  hashes = [
    "h1:H6+QHmWpSN1Yqod1WRrfLzva4Qz+MG8552WzkFGdC3Y=",
    "h1:yfOWdT1ZU+HlOGYsGnuHl9KJZbnBDkblg04DB0FWHpM=",
    "zh:274c551b82cd3eb72fc73800a94abb448c33d7fd91200b93f777446b7ef2f027",
    "zh:3a31abff6fb14555477117d893df99e44d9da6b9aa2c46a8d222b7cfdf3cac8a",
    "zh:3b684b45db5c112005b29a65b90cbcbe559a090c6876275e7af0a39e5e38593c",
    "zh:45bfb6904d5fcaac633a193ef7199d83557b285cbd8555d20fcc55387a3610f7",
    "zh:b2fe750843c6bcf7a6b92ea28a78e841831e2427c454d9d87d974d9aa746dde6",
    "zh:e9697f60924f6523bf3d29574dd47e274cdc624b7a0020f23d0507f9d50fd4b1",
    "zh:f809ab383cca0a5f83072981c64208cbd7fa67e986a86ee02dd2c82333221e32",
  ]
}

provider "registry.terraform.io/random-things/string-functions" {
  version     = "0.5.0"
  constraints = "0.5.0"
  hashes = [
    "h1:1dI4faSm2YjN1mio7M5alMMF+IW1O/PR2iw+WVch7tg=",
    "h1:LX7QH8QVLizR19T0Jnqji3Jbapb6Hd+frCz5UdN7Bwg=",
    "zh:152dffdb99b941e787a0b8e4dcdac255c764eb31f7fd1d4a67da2f74ae238409",
    "zh:4ef4c0a1c328ae6887ad820ec3d3c0a1e6ebb97f5dc250532fa6dbcc44b59a01",
    "zh:56ea3f399856d16641344dde443ea424464b5c679152080fc43c60c5aafb7f85",
    "zh:5883d75d172d619fb5d12c8a98c8ca79c62f4b3d5fb2d4f7334e6082006ac149",
    "zh:5a1bc9081bbd16ad8f1115e213eca91e139f9e51cc51106b7eaaeb2148753e93",
    "zh:5f9b69527f0ca60c36c5a545c5722c970ab46c626063cf3c225cab80ec997cfc",
    "zh:602761ab5b8895c6e340d8b669089405149f53b0a5fea45d9551942a7b6ad349",
    "zh:7308a80ee1afbab7184c8fe81b459bb574afa2e673085e6f824c8fc6fb8ee39a",
    "zh:813df5658579e63ffa798946a7197fab38d84020c8057cbb0009bf6147bd83ec",
    "zh:8beb087809c8e924d0d970a29305b91224d725c0ae68491d5e285e2aa10eebeb",
    "zh:9f3764fe138fac554ce100a72ca03cd6308131b90c8d9d855c2a7bc0ed944560",
    "zh:d5346587487c2d39f93c17715847aa9564132bbc0bb1b41bda73608fba260c63",
    "zh:e359a6772d6ad6b6e8e5810d4d68e0ce0fc0aaf546dfc52c17bfcc90338a30be",
    "zh:eb016f777c5199c0b3e4b8e9b8c191f3d729577d9c531caeb08df7d706f31a42",
    "zh:f809ab383cca0a5f83072981c64208cbd7fa67e986a86ee02dd2c82333221e32",
  ]
}
