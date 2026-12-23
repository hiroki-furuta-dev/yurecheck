using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using Xunit;

namespace Yurecheck.Trace.Tests
{
    public class TraceWriterTests
    {
        private static readonly long[] TwoByTwo = { 2, 2 };
        private static readonly long[] TwoByThree = { 2, 3 };

        [Theory]
        [InlineData("json_nested.vectors", 19)]
        [InlineData("json_numbers.vectors", 237)]
        public void CSharpのJSONはPythonの正準の書き方と同じバイト列(string name, int count)
        {
            var cases = VectorFile.Json(name);
            Assert.Equal(count, cases.Count);
            Assert.All(cases, found => Assert.Equal(Text(found.Expect), Text(found.Value.Line())));
        }

        [Theory]
        [InlineData("trace_unity.vectors")]
        [InlineData("trace_unreal.vectors")]
        public void CSharpの書き手はPythonの書き手と同じ目録と配列を出す(string name)
        {
            var (recording, expect) = VectorFile.Trace(name);
            Assert.Equal(10, expect.Count);
            Same(expect, TraceWriter.Files(recording));
        }

        [Fact]
        public void CSharpの書き手はフォルダに書いた後も同じバイト列()
        {
            var (recording, expect) = VectorFile.Trace("trace_unreal.vectors");
            string directory = Path.Combine(Path.GetTempPath(), Path.GetRandomFileName());
            TraceWriter.Write(directory, recording);
            var read = Directory.GetFiles(directory, "*", SearchOption.AllDirectories)
                .ToDictionary(path => Path.GetRelativePath(directory, path).Replace('\\', '/'), File.ReadAllBytes);
            Directory.Delete(directory, true);
            Same(expect, read);
        }

        [Theory]
        [InlineData(double.NaN)]
        [InlineData(double.PositiveInfinity)]
        [InlineData(double.NegativeInfinity)]
        public void CSharpのJSONは有限でない数を拒む(double value)
        {
            Assert.Throws<ArgumentException>(() => JsonValue.Number(value));
        }

        [Fact]
        public void CSharpの書き手は頭書きが配列の欄を持てば拒む()
        {
            var (recording, _) = VectorFile.Trace("trace_unity.vectors");
            var header = new Dictionary<string, JsonValue>(recording.Header) { ["arrays"] = JsonValue.Null };
            var doubled = new Recording(header, recording.Arrays, recording.Ticks, recording.Events, recording.Summary);
            Assert.Throws<ArgumentException>(() => TraceWriter.Files(doubled));
        }

        [Fact]
        public void CSharpの書き手は形と値の数が合わない配列を拒む()
        {
            Assert.Throws<ArgumentException>(() => ArrayBlock.Of(TwoByTwo, new double[6]));
            Assert.Throws<ArgumentException>(() => ArrayBlock.Of(Array.Empty<long>(), new byte[1]));
            Assert.Equal(TwoByThree, ArrayBlock.Of(TwoByThree, new float[6]).Shape);
        }

        [Fact]
        public void CSharpのJSONは片割れのサロゲートを拒む()
        {
            Assert.Throws<EncoderFallbackException>(() => JsonValue.Text("\ud800").Line());
        }

        private static string Text(byte[] data) => Encoding.UTF8.GetString(data);

        private static void Same(IReadOnlyDictionary<string, byte[]> expect, IReadOnlyDictionary<string, byte[]> found)
        {
            Assert.Equal(expect.Keys.Order(), found.Keys.Order());
            Assert.All(expect, file => Assert.Equal(file.Value, found[file.Key]));
        }
    }
}
