"""普通话音节表（不计声调，不收叹词音节），ASCII 写法：ü 写作 v（lv、lve、nv、nve），j、q、x、y 后的 ü 按《汉语拼音方案》写作 u。

按声母逐行列出，便于逐条审阅。整理依据：《汉语拼音方案》的声母表、韵母表与拼写规则，以及普通话声韵拼合规律。
不收的叹词音节：o、ê、ei、yo、lo、m、n、ng、hm、hng（这些音节只用于叹词或语气词）。
个别生僻音节（如 den、nou、kei、zhei、shei、rua、chua、dia、eng）收入，因为它们对应非叹词的字。
"""
ROWS = {
    '':   'a e ai ao ou an en ang eng er '
          'yi ya ye yao you yan yin yang ying yong '
          'wu wa wo wai wei wan wen wang weng '
          'yu yue yuan yun',
    'b':  'ba bo bai bei bao ban ben bang beng bi bie biao bian bin bing bu',
    'p':  'pa po pai pei pao pou pan pen pang peng pi pie piao pian pin ping pu',
    'm':  'ma mo me mai mei mao mou man men mang meng mi mie miao miu mian min ming mu',
    'f':  'fa fo fei fou fan fen fang feng fu',
    'd':  'da de dai dei dao dou dan den dang deng dong di dia die diao diu dian ding du duo dui duan dun',
    't':  'ta te tai tao tou tan tang teng tong ti tie tiao tian ting tu tuo tui tuan tun',
    'n':  'na ne nai nei nao nou nan nen nang neng nong ni nie niao niu nian nin niang ning nu nuo nuan nv nve',
    'l':  'la le lai lei lao lou lan lang leng long li lia lie liao liu lian lin liang ling lu luo luan lun lv lve',
    'g':  'ga ge gai gei gao gou gan gen gang geng gong gu gua guo guai gui guan gun guang',
    'k':  'ka ke kai kei kao kou kan ken kang keng kong ku kua kuo kuai kui kuan kun kuang',
    'h':  'ha he hai hei hao hou han hen hang heng hong hu hua huo huai hui huan hun huang',
    'j':  'ji jia jie jiao jiu jian jin jiang jing jiong ju jue juan jun',
    'q':  'qi qia qie qiao qiu qian qin qiang qing qiong qu que quan qun',
    'x':  'xi xia xie xiao xiu xian xin xiang xing xiong xu xue xuan xun',
    'zh': 'zha zhe zhi zhai zhei zhao zhou zhan zhen zhang zheng zhong zhu zhua zhuo zhuai zhui zhuan zhun zhuang',
    'ch': 'cha che chi chai chao chou chan chen chang cheng chong chu chua chuo chuai chui chuan chun chuang',
    'sh': 'sha she shi shai shei shao shou shan shen shang sheng shu shua shuo shuai shui shuan shun shuang',
    'r':  're ri rao rou ran ren rang reng rong ru rua ruo rui ruan run',
    'z':  'za ze zi zai zei zao zou zan zen zang zeng zong zu zuo zui zuan zun',
    'c':  'ca ce ci cai cao cou can cen cang ceng cong cu cuo cui cuan cun',
    's':  'sa se si sai sao sou san sen sang seng song su suo sui suan sun',
}

def syllables():
    out = []
    for ini, row in ROWS.items():
        for s in row.split():
            assert s.startswith(ini), (ini, s)
            out.append(s)
    assert len(out) == len(set(out)), '音节重复'
    return sorted(out)

def prefixes(syl):
    p = set()
    for s in syl:
        for i in range(1, len(s) + 1):
            p.add(s[:i])
    return sorted(p, key=lambda x: (len(x), x))

if __name__ == '__main__':
    s = syllables(); p = prefixes(s)
    print('音节', len(s), '前缀（含完整音节）', len(p), '最长', max(map(len, s)), '用到的字母', ''.join(sorted(set(''.join(s)))))
