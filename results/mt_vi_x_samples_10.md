# 10 câu mẫu, bốn ngôn ngữ đích (điểm dừng 2)

Cùng 10 câu FLEURS cho cả bốn cặp, chọn ngẫu nhiên (seed 0), không chọn theo chất lượng. Đầu vào là đúng thứ app dịch:
bản ghi âm → nhận dạng → thêm dấu câu → dịch từng đoạn ("|||" là chỗ ngắt đoạn). Câu tham chiếu là bản dịch của người trong FLEURS.
Nhiều lỗi dịch bắt đầu từ lỗi nhận dạng, nên hãy so dòng **App nghe** với dòng **Gốc** trước.

Nguồn: `results/mt_vi_{fr,zh,ja,ko}_samples.tsv`.

## 1. Câu 1749

- **Gốc:** Khu vực này được cai trị bởi Chính phủ Pháp "Vichy". Đây là những người Pháp đã làm hòa với người Đức vào năm 1940 và bắt tay với quân xâm lược thay vì chiến đấu chống lại chúng.
- **App nghe:** Khu vực này được cai trị bởi chính phủ Pháp. ||| quy chế ||| Đây là những người Pháp đã làm hòa với người Đức vào năm, một ngàn, chín trăm, bốn mươi và bắt tay với quân xâm lược thay vì chiến đấu chống lại chúng.

| Ngôn ngữ | Bộ dịch | Bản dịch |
|---|---|---|
| Pháp | NLLB-600M | Cette région est gouvernée par le gouvernement français. réglementation Ce sont les Français qui se sont réconciliés avec les Allemands en cinq mille, neuf cents, quarante ans et se sont joints aux troupes envahissantes au lieu de se battre contre elles. |
| Pháp | *tham chiếu* | Elle était gouvernée par les Français de Vichy, des Français qui ont fait la paix avec les Allemands en 1940 et ont collaboré avec l'occupant au lieu de l'affronter. |
| Trung (giản thể) | M2M100 | 该地区由法国政府统治。 规则 這是法國人與德國人在五、一千、九百、四十年和解,並與侵略者握手,而不是與他們作戰。 |
| Trung (giản thể) | Argos qua tiếng Anh | 该地区由法国政府统治. 规则 这些是当年与德军讲和的法国人,一千,九百,四十人,与入侵者握手,而不是与他们作战. |
| Trung (giản thể) | NLLB-600M | 这个地区由法国政府管理. 规则 这些是法国人在五,千,九百,四十年与德国人结盟,与侵略者握手,而不是与他们作战. |
| Trung (giản thể) | *tham chiếu* | 它由“维希”法国人统治。这些法国人在 1940 年与德国人达成了和平协议，不反抗侵略者，而是和他们合作。 |
| Nhật | M2M100 | この地域はフランス政府が支配している。 規則 これらは、フランス人がドイツ人と、千、九百、四十年に和解し、彼らと戦う代わりに侵略軍と手を伸ばした。 |
| Nhật | *tham chiếu* | 統治者は「ビシー」のフランス人たちでした。彼らは1940年にドイツ軍と和平を結び、侵略者と戦うのではなく、侵略者に協力したフランス人たちです。 |
| Hàn | M2M100 | 이 지역은 프랑스 정부에 의해 통치됩니다. 규정 이것은 프랑스인들이 독일인들과 5년, 1,000, 900, 40년에 합의하고 그들과 싸우는 대신 침략군과 손을 잡았다. |
| Hàn | *tham chiếu* | "거기는 ""비시"" 프랑스의 지배를 받았다. 이들은 1940년 독일과 강화를 택한 프랑스인들로 침략자들에 맞서 싸우기보다 동조한 사람들이다." |

## 2. Câu 1677

- **Gốc:** Ngày nay, những loại côn trung không thể gập cánh lại chỉ có chuồn chuồn và những con phù du.
- **App nghe:** Ngày nay, những lỗi côn trùng. ||| Không thể gặp cánh, lại chỉ có chuồng chùa và những con phù du.

| Ngôn ngữ | Bộ dịch | Bản dịch |
|---|---|---|
| Pháp | NLLB-600M | Aujourd'hui, ce sont les insectes. Il n'y a pas d'aile, il n'y a que les temples et les plumes. |
| Pháp | *tham chiếu* | Aujourd'hui, les seuls insectes qui ne peuvent pas replier leurs ailes sont les mouches dragons et les éphémères. |
| Trung (giản thể) | M2M100 | 今天,昆虫的错误。 不能看到翅膀,只剩下寺院和子。 |
| Trung (giản thể) | Argos qua tiếng Anh | 今天,昆虫的错误。 眼不见翼,只见庙摊和麻黄. |
| Trung (giản thể) | NLLB-600M | 现在,昆虫的错误. 没有翅膀,只有寺院和木偶. |
| Trung (giản thể) | *tham chiếu* | 如今，唯一不能向后折叠翅膀的昆虫是蜻蜓和蜉蝣。 |
| Nhật | M2M100 | 今日は昆虫のミスです。 翼を見ることができず、ただの寺院や魔術師がいる。 |
| Nhật | *tham chiếu* | 現在、翅を折り返すことができない昆虫はトンボとカゲロウのみです。 |
| Hàn | M2M100 | 오늘날, 곤충의 실수. 날개를 찾을 수 없고, 단지 성전과 마법사들이 있습니다. |
| Hàn | *tham chiếu* | 오늘날 날개를 접을 수 없는 곤충은 잠자리와 파리밖에 없습니다. |

## 3. Câu 1687

- **Gốc:** Sự phân tách và tái kết hợp diễn ra qua lại giữa hai nhóm qua mỗi thế hệ.
- **App nghe:** Sự phân tách và tái kết hợp diễn ra qua lại giữa hai nhóm qua mỗi thế hệ.

| Ngôn ngữ | Bộ dịch | Bản dịch |
|---|---|---|
| Pháp | NLLB-600M | La séparation et le regroupement se produisent entre les deux groupes au fil des générations. |
| Pháp | *tham chiếu* | La ségrégation et la recombinaison font alterner les variations entre les deux bassins à chaque génération. |
| Trung (giản thể) | M2M100 | 分裂和重新组合发生在两组之间,经过一代。 |
| Trung (giản thể) | Argos qua tiếng Anh | 分离和重组在每代人之间进行。 |
| Trung (giản thể) | NLLB-600M | 两组之间的分离和重组发生在每一代之间. |
| Trung (giản thể) | *tham chiếu* | 由于分离和重组，变异在每一代的两个库之间来回变动。 |
| Nhật | M2M100 | 分離と再統合は、各世代を通じて2つのグループの間で繰り返される。 |
| Nhật | *tham chiếu* | 棲み分けと組み換えは、世代ごとに2つのプールの間を行き来しながら変異をシャッフルします。 |
| Hàn | M2M100 | 분리와 재연합은 각 세대에 걸쳐 두 그룹 사이에서 일어난다. |
| Hàn | *tham chiếu* | 분리 및 재조합은 각 세대마다 두 유전자풀 사이에서 일어난 변이를 이리저리 뒤섞습니다. |

## 4. Câu 1675

- **Gốc:** Mọi danh từ, kế bên từ Sie dành cho bạn, luôn bắt đầu bằng một chữ viết hoa, ngay cả khi ở giữa câu.
- **App nghe:** Mỗi danh từ kế bên từ c. ||| cho bạn luôn bắt đầu bằng một chữ viết hoa ngay cao thi ||| Ở giữa câu.

| Ngôn ngữ | Bộ dịch | Bản dịch |
|---|---|---|
| Pháp | NLLB-600M | Chaque nom à côté vient de c. pour que vous commenciez toujours par une lettre d'écriture. Au milieu de la phrase. |
| Pháp | *tham chiếu* | Tous les noms, suivis du mot Sie qui signifie vous, commencent toujours par une majuscule, même au milieu d’une phrase. |
| Trung (giản thể) | M2M100 | 每個名字都從C的後方。 让你总是从一张花写的开始。 在句子中间。 |
| Trung (giản thể) | Argos qua tiếng Anh | C旁边的每个名词. 让你从一个完美的大写字母开始 于中句中说. |
| Trung (giản thể) | NLLB-600M | 每个隔壁的字母都是从c. 让你总是用一个字母开始. 在句子中. |
| Trung (giản thể) | *tham chiếu* | 除去表示您的“Sie”之外的所有名词都应以大写字母开头，即使在句子中间也应如此。 |
| Nhật | M2M100 | それぞれの名前はCの後ろから。 常に花の書き込みで始まります。 言葉の真ん中に。 |
| Nhật | *tham chiếu* | すべての名詞は、「あなた」を指す単語Sieと同様に、文の途中であっても常に大文字で始まります。 |
| Hàn | M2M100 | 각 이름은 C의 뒤쪽에서 나온다. 당신은 항상 꽃의 글자로 시작할 수 있습니다. 문장의 중간에 있습니다. |
| Hàn | *tham chiếu* | 당신이라는 의미의 Sie라는 단어와 함께 쓰이는 모든 명사는 문장의 중간에서도 항상 대문자로 시작된다. |

## 5. Câu 1829

- **Gốc:** Khách du lịch đến các nước tính thuế cao đôi khi có thể tiết kiệm được số tiền đáng kể, đặc biệt là với những sản phẩm như đồ uống có cồn và thuốc lá.
- **App nghe:** Khách du lịch đến các nước tính thuế cao đôi khi có thể tiết kiệm được số tiền đáng kể, đặc biệt là với những sản phẩm như đồ uống có cồn và thuốc lá.

| Ngôn ngữ | Bộ dịch | Bản dịch |
|---|---|---|
| Pháp | NLLB-600M | Les voyageurs qui se rendent dans des pays où les taxes sont élevées peuvent parfois économiser beaucoup d'argent, en particulier sur des produits tels que les boissons alcoolisées et les cigarettes. |
| Pháp | *tham chiếu* | Les voyageurs à destination de pays où les taxes sont élevées peuvent parfois faire des économies considérables, en particulier sur des produits comme les boissons alcoolisées ou le tabac. |
| Trung (giản thể) | M2M100 | 到达高税国的游客有时会节省大量的资金,尤其是酒精饮料和烟草等产品。 |
| Trung (giản thể) | Argos qua tiếng Anh | 高税收计算中的游客有时可以节省大量资金,特别是用酒精和烟草等产品. |
| Trung (giản thể) | NLLB-600M | 游客到高税国有时可以节省大量的资金,特别是在饮料和烟草等产品上. |
| Trung (giản thể) | *tham chiếu* | 前往课征重税的国家/地区的旅客有时可以省下一大笔钱，在这些地方购买酒水和烟草等产品特别划算。 |
| Nhật | M2M100 | 高税国への旅行者は、特にアルコール飲料やタバコなどの製品で、時には大きな金額を節約することができます。 |
| Nhật | *tham chiếu* | 税金の高い国を訪れる旅行者は、特に酒類やたばこなどの商品でかなりの金額を節約できることがあります。 |
| Hàn | M2M100 | 높은 세금 국가에 여행하는 사람들은 때때로 알콜 음료와 담배와 같은 제품으로 상당한 금액을 절약 할 수 있습니다. |
| Hàn | *tham chiếu* | 무거운 세금을 물리는 국가의 여행객들은 때때로 상당한 금액을 아낄 수 있다. 특히 주류나 담배를 살 때 그렇다. |

## 6. Câu 1695

- **Gốc:** Vào mùa hè, mọi người thường hay thưởng thức một món đơn giản và phổ biến có tên là Pa amb Pli: gồm bánh mì dùng kèm dầu ô-liu, cà chua và bất cứ gia vị nào sẵn có như phô mai, cá ngừ, vv... vào bữa tối
- **App nghe:** Và mùa hè, mọi người tưởng hay thưởng thức. ||| Một món nơi giãn và phổ biến có tên là Ba Am. ||| Bánh mì dùng kèm dầu ô liu ||| Cà chua và bất cứ gia vị nào sẵn cói như phô mai, cá ngừi. ||| Vân Vân vào buổi tối.

| Ngôn ngữ | Bộ dịch | Bản dịch |
|---|---|---|
| Pháp | NLLB-600M | Et l'été, tout le monde pensait que c'était amusant. Il y a un plat populaire appelé Ba Am. Pain à l'huile d'olive Les tomates et les autres épices comme le fromage, le thon. C'était le soir. |
| Pháp | *tham chiếu* | Un dîner simple et populaire, surtout en été, est le Pa amb Oli : du pain avec de l'huile d'olive, de la tomate et tous les condiments disponibles, tels que le fromage, le thon, etc. |
| Trung (giản thể) | M2M100 | 夏天,每个人都想,或者享受。 一个有趣和流行的地方,名为三阿姆。 面包用橄榄油 巧克力和任何可用的香料,如奶酪,鱼。 那天晚上,我。 |
| Trung (giản thể) | Argos qua tiếng Anh | 而在夏天,人们会思考或享受. 一种被称为"三安"的液体和流行的菜肴. 面包加橄榄油。 番茄和任何香料,如奶酪,金枪鱼。 晚参云. |
| Trung (giản thể) | NLLB-600M | 在夏天,大家都想好好玩. 一个非常受欢迎的地方叫做Ba Am. 面包含有橄 ?? 油 番茄和任何其他味道都可以,比如奶酪,海豚. 在晚上. |
| Trung (giản thể) | *tham chiếu* | Pa amb Oli 是一种在夏天尤为流行的简单晚餐：面包搭配橄榄油、番茄，手头上任何佐料都可加入，比如奶酪、金枪鱼等。 |
| Nhật | M2M100 | そして、夏は、誰もが考えたり楽しんだりする。 広々と人気のある場所は、名前の3 Amです。 パンはオリーブオイルを含む。 チョコレートやチーズ、ニンジンなどのあらゆるスパイダーが用意されています。 夕方にふさわしい。 |
| Nhật | *tham chiếu* | 特に夏場には、オリーブオイルを塗ったパンにトマトとチーズ、チューナなどの調味料を加えた「パンボリ」というシンプルな料理が人気です。 |
| Hàn | M2M100 | 그리고 여름, 사람들은 생각하거나 즐길 수 있습니다. 넓고 인기있는 장소 이름은 Ba Am입니다. 빵은 올리브 오일을 사용합니다. 토마토와 치즈, 옥수수와 같은 사용할 수있는 모든 요리법. 그리고 저녁에 앉아있다. |
| Hàn | *tham chiếu* | 단순하면서도 특히 여름철에 인기 있는 저녁식사는 치즈나 참치 등과 같은 손쉽게 구할 수 있는 양념과 토마토, 올리브오일을 곁들인 빵인 파 엠브 올리입니다. |

## 7. Câu 1662

- **Gốc:** Về cơ bản, hợp kim là hỗn hợp của hai kim loại trở lên. Đừng quên rằng có nhiều nguyên tố trên bảng tuần hoàn.
- **App nghe:** Về cơ bản, họp kim là hỗn hợp của hai kim loại trở lên. Đừng quên rằng có nhiều nguyên tố trên bảng tuần hoàn.

| Ngôn ngữ | Bộ dịch | Bản dịch |
|---|---|---|
| Pháp | NLLB-600M | L'assemblage est essentiellement un mélange de deux métaux ou plus. N'oubliez pas qu'il y a beaucoup d'éléments sur le tableau. |
| Pháp | *tham chiếu* | Les alliages sont essentiellement un mélange de deux métaux ou plus. N'oubliez pas que le tableau périodique comporte de nombreux éléments. |
| Trung (giản thể) | M2M100 | 基本上,针组合是两个金属或更高的混合物。不要忘记,在循环表上有许多元素。 |
| Trung (giản thể) | Argos qua tiếng Anh | 基本上,针会是两种金属的混合物。别忘了周期表上有许多元素. |
| Trung (giản thể) | NLLB-600M | 从本质上讲,针头结合是两个或以上的金属的混合物. 请记住,周期表上有很多元素. |
| Trung (giản thể) | *tham chiếu* | 合金基本上由两种或以上金属混合而成。不要忘记一点，元素周期表上有很多元素。 |
| Nhật | M2M100 | 基本的には、針の集合は、2つの金属の混合物です。周期表には多くの要素があることを忘れないでください。 |
| Nhật | *tham chiếu* | 合金とは、基本的には2種類以上の金属の混合物です。周期表に載っているたくさんの元素を思い出してください。 |
| Hàn | M2M100 | 기본적으로, 바늘 모임은 두 개 이상의 금속의 혼합물입니다. 서클 테이블에 많은 요소가 있다는 것을 잊지 마십시오. |
| Hàn | *tham chiếu* | 합금은 기본적으로 금속 두 개 이상의 혼합물이다. 주기율표 상에 원소가 많이 있다는 것을 잊지 마라. |

## 8. Câu 1976

- **Gốc:** Các cầu thủ đập bóng vị trí giữa Sachin Tendulkar và Rahul Dravid đã chơi tốt và là cặp đối tác ở đường chạy một trăm.
- **App nghe:** Các cầu thủ đập bóng vị trí giữa Sachin. ||| Tendon K và Ronald David đã chơi top. ||| Và là cặp đối tác ở đường chạy một trăm.

| Ngôn ngữ | Bộ dịch | Bản dịch |
|---|---|---|
| Pháp | NLLB-600M | Les joueurs battent le ballon au milieu de Sachin. Tendon K et Ronald David ont joué au top. Et c'est une paire de partenaires sur la piste de 100. |
| Pháp | *tham chiếu* | Les batteurs d'ordre moyen, Sachin Tendulkar et Rahul Dravid, ont obtenu de bons résultats et ont accompli un century ensemble. |
| Trung (giản thể) | M2M100 | 球员打球在萨金之间的位置。 特登·K和罗纳德·戴维(Ronald David)已经在球场上。 和伴侣在路上跑一百。 |
| Trung (giản thể) | Argos qua tiếng Anh | 玩家在萨钦的中间击中位置. Tendon K和Ronald David打过顶级比赛. 并且是两个搭档在100跑步. |
| Trung (giản thể) | NLLB-600M | 球员们在萨赫恩中位. 泰登·K和罗纳德·戴维都在打球. 在百路上是一对伴侣. |
| Trung (giản thể) | *tham chiếu* | 中局击球手萨钦·坦杜尔卡和拉胡尔·德拉维德表现出色，搭档取得了 100 跑的成绩。 |
| Nhật | M2M100 | プレイヤーはサキンの間でポジションボールを打った。 テンドン・Kとロナルド・デイヴィッドがトップをプレー。 そして、一百の道を走るパートナーである。 |
| Nhật | *tham chiếu* | 中軸のバッツマン、サチン・テンドルカール、ラホール・ドラヴィッドが連携してうまく試合を運び、100ランを達成しました。 |
| Hàn | M2M100 | 플레이어는 Sachin 사이에 위치 공을 타고있다. 테든 K와 로널드 데이비드가 맨 위를 차지했다. 그리고 경로에있는 파트너 커플 100입니다. |
| Hàn | *tham chiếu* | 중간 순서 크리켓 배트맨인 사친 텐둘카르와 라훌 드라비드는 훌륭한 성적을 냈으며 100런 파트너쉽을 이뤄냈습니다. |

## 9. Câu 1983

- **Gốc:** Từ văn minh xuất phát từ civilis trong tiếng Latinh, nghĩa là thuộc nhân dân, liên quan đến civis trong tiếng Latinh, nghĩa là công dân, và civitas, nghĩa là thành phố hay thành bang, và nó cũng phần nào xác định quy mô của xã hội.
- **App nghe:** Từ văn minh xuất phát từ Sevilla trong tiếng Latinh ||| Nghĩa là thuộc nhân dân. ||| Liên quan đến Civic trong tiếng Latinh nghĩa là công dân. ||| Và civic touch nghĩa là thành phố hay thành bang, và nó cũng phần nào xác định quy mô của xã hội.

| Ngôn ngữ | Bộ dịch | Bản dịch |
|---|---|---|
| Pháp | NLLB-600M | Le mot civilisation vient de Séville en latin C'est du peuple. Il est associé à Civic en latin qui signifie citoyen. Et civic touch signifie ville ou État, et cela détermine en partie l'ampleur de la société. |
| Pháp | *tham chiếu* | Le terme « civilisation » est dérivé du mot latin « civilis », qui signifie civil et qui est apparenté aux mots latins « civis », qui signifie citoyen, et « civitas », qui veut dire grande ville ou ville-État et qui indique aussi, en quelque sorte, la taille de la société à laquelle il se rapporte. |
| Trung (giản thể) | M2M100 | 从西维利亚出发的文明在拉丁语 也就是说,属于人民。 在拉丁语中,Civic的意思是公民。 Civic touch 是指城市或州,它也部分定义了社会的规模。 |
| Trung (giản thể) | Argos qua tiếng Anh | 来自文明的塞维利亚语是拉丁语. 意为属于众生. Cincesc在拉丁语中的意思是公民. 而公民拖车是指城市或国家,它也定义了社会的规模。 |
| Trung (giản thể) | NLLB-600M | "文明"来自拉丁语的塞维利亚. 这意味着它属于人民. 与"公民"相关的拉丁语意思是公民. 公民触摸意味着一个城市或一个国家,它也在一定程度上决定了社会的规模. |
| Trung (giản thể) | *tham chiếu* | “文明”一词来自拉丁语“civilis”（意为“公民的”），与拉丁语"civis"（意为“公民”）及"civitas"（意为“城市”或“城邦”）都有关，这也以某种方式定义了社会的规模。 |
| Nhật | M2M100 | 文明の言葉は、ラテン語でセビリアから来ています。 つまり、国民に属する。 ラテン語で「Civic」は「市民」を意味します。 「Civic touch」は、都市や州を意味し、社会の規模を部分的に定義します。 |
| Nhật | *tham chiếu* | 文明という言葉は、市民を意味するラテン語の形容詞civilisから来ており、市民を意味するラテン語の名詞civis、都市や都市国家を意味し、何らかの形で社会の規模を定義するcivitasという名詞に関係しています。 |
| Hàn | M2M100 | 문명의 단어는 라틴어로 세비야에서 유래합니다. 즉 국민에 속한다. 라틴어로 Civic은 시민을 의미합니다. 그리고 civic touch는 도시 또는 주를 의미하며, 그것은 또한 사회의 규모를 부분적으로 결정합니다. |
| Hàn | *tham chiếu* | 문명이라는 단어는 '시민답다'를 뜻하는 라틴어 시빌리스(civilis), 시민을 뜻하는 라틴어 시비스(civis), 그리고 도시 혹은 도시 주를 뜻하는 라틴어 시비타스(citavas)에서 비롯된 것으로 사회의 규모를 정의합니다. |

## 10. Câu 1857

- **Gốc:** Ông nói thêm: "tuy vậy, không nên yêu cầu các em thực hiện những bổn phận không phù hợp với giai đoạn phát triển, trách nhiệm và khả năng của mình.”
- **App nghe:** Ông nói thêm, tuy vậy, không nên yêu cầu các em thực hiện những bổn phận không phù hợp với giai đoạn phát triển trách nhiệm và khả năng của mình.

| Ngôn ngữ | Bộ dịch | Bản dịch |
|---|---|---|
| Pháp | NLLB-600M | Il a ajouté, cependant, qu'on ne devrait pas leur demander d'effectuer des tâches qui ne correspondent pas à leur stade de développement des responsabilités et des capacités. |
| Pháp | *tham chiếu* | Il a ajouté qu’« on ne devrait cependant pas leur demander d’assumer des obligations qui dépassent leur stade de développement, leur responsabilité et leurs capacités. » |
| Trung (giản thể) | M2M100 | 他补充说,但是,不应该要求你们履行不符合自己的责任和能力发展阶段的职责。 |
| Trung (giản thể) | Argos qua tiếng Anh | 然而,他补充说,不应要求儿童完成与其责任和能力发展不协调的任务。 |
| Trung (giản thể) | NLLB-600M | 他补充说,不过,不应该要求孩子承担不符合自己的责任和能力发展阶段的职责. |
| Trung (giản thể) | *tham chiếu* | 他补充道，“然而，他们不应该被要求承担超出其发展阶段、责任和能力范围的义务。” |
| Nhật | M2M100 | 彼はさらに、責任と能力の発展段階に合わない義務を果たすことを要求するべきではないと述べた。 |
| Nhật | *tham chiếu* | 「しかし、発展段階、責任、能力を超えた義務を負うことを求められてはならない」と付け加えました。 |
| Hàn | M2M100 | 그럼에도 불구하고, 그들은 자신의 책임과 능력 개발 단계와 일치하지 않는 의무를 수행하도록 요구해서는 안 된다. |
| Hàn | *tham chiếu* | "후 주석은 ""그렇다 해서 그들에게 그 발달단계와 책임 범위, 능력을 벗어나는 의무를 지라고 요구해서는 안 된다""라고 덧붙였다." |
